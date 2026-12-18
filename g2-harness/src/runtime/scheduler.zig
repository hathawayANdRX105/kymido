//! Scheduler：持有 Agent，每个 Agent 通过自己的循环跑一个 turn。
//! 工作流（Agent.run）与调度（本结构）保持分离。
//! 当前是单进程、单线程调度器；agents map 与 Agent.records 不做跨线程同步。

const std = @import("std");
const Model = @import("../model.zig").Model;
const Tool = @import("../tool/root.zig").Tool;
const Agent = @import("agent.zig").Agent;
const AgentSnapshot = @import("agent.zig").Snapshot;
const AgentState = @import("agent.zig").AgentState;
const Record = @import("agent.zig").Record;
const Observer = @import("agent.zig").Observer;
const Control = @import("agent.zig").Control;
const StopReason = @import("agent.zig").StopReason;
const storage_root = @import("../storage/root.zig");
const Storage = storage_root.Storage;
const SessionFilter = storage_root.SessionFilter;
const SessionSummary = storage_root.SessionSummary;
const WorkspaceInfo = storage_root.WorkspaceInfo;
const Context = @import("../context/root.zig");

pub const Scheduler = struct {
    allocator: std.mem.Allocator,
    io: std.Io,
    storage: *Storage,
    model: ?*const Model,
    tools: []const Tool,
    /// 压缩策略（窗口/阈值），由 main 从 Config 注入；默认值供测试。
    context_options: Context.Options = .initial,
    /// 已注册的 Agent，key 是 agent id。ACP 的 sessionId 就映射到这里的 id。
    agents: std.AutoHashMapUnmanaged(u64, *Agent) = .empty,
    /// 串行化准入、agents map 增删与元数据操作；turn 执行期间不持有。
    mutex: std.Io.Mutex = .init,
    /// 正在运行的会话 id；只在 mutex 下读写，worker 不查 map。
    running: std.AutoHashMapUnmanaged(u64, void) = .empty,
    /// 全局并发上限；默认保持单 turn，由产品配置放开。
    max_concurrent_turns: u32 = 1,
    /// 下一个候选 id；新建 Agent 时从这里开始找空位。
    next_agent_id: u64 = 1,

    pub const Error = std.mem.Allocator.Error || Storage.Error || error{
        AgentExists,
        AgentNotFound,
        SessionNotFound,
        IdSpaceExhausted,
        Busy,
        NotRegistered,
        ModelUnavailable,
    };

    pub fn init(
        allocator: std.mem.Allocator,
        io: std.Io,
        storage: *Storage,
        model: ?*const Model,
        tools: []const Tool,
    ) Scheduler {
        return .{ .allocator = allocator, .io = io, .storage = storage, .model = model, .tools = tools };
    }

    pub fn deinit(self: *Scheduler) void {
        var it = self.agents.valueIterator();
        while (it.next()) |agent| {
            agent.*.deinit();
            self.allocator.destroy(agent.*);
        }
        self.agents.deinit(self.allocator);
        self.running.deinit(self.allocator);
    }

    /// 设置会话的工作目录（工具的执行环境）并落盘。重复设置时替换旧值。
    /// 运行中的会话拒绝修改：worker 正在借用这份 cwd。
    pub fn setCwd(self: *Scheduler, agent_id: u64, cwd: []const u8) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.running.contains(agent_id)) return error.Busy;
        // 未加载的会话也要能写 cwd：session/list 只看持久化，
        // 等 session/load 真正注册 Agent 时再同步到运行时缓存。
        try self.storage.saveCwd(agent_id, cwd);
        if (self.agents.get(agent_id)) |agent| try agent.setCwd(cwd);
    }

    /// 未设置的会话回落到进程 cwd。
    pub fn cwdOf(self: *Scheduler, agent_id: u64) []const u8 {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        const agent = self.agents.get(agent_id) orelse return ".";
        return agent.cwd orelse ".";
    }

    pub fn register(self: *Scheduler, agent: Agent) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        return self.registerLocked(agent);
    }

    fn registerLocked(self: *Scheduler, agent: Agent) Error!void {
        // 约定：无论成功失败，agent 的所有权都交给 Scheduler，调用方不要再 deinit。
        var pending = agent;
        errdefer pending.deinit();

        if (self.agents.contains(pending.id)) return error.AgentExists;

        const owned = try self.allocator.create(Agent);
        errdefer self.allocator.destroy(owned);

        owned.* = pending;
        // turn 落盘由 Agent 自己做，注册时把进程的私有库句柄交给它。
        owned.storage = self.storage;
        // put 失败时 owned 还没进 map，记录要由它释放（先于 destroy 执行）。
        errdefer owned.deinit();
        // 记录已交给 owned，把 pending 变成空壳，避免 errdefer 二次释放。
        pending = .{ .id = pending.id };
        try self.agents.put(self.allocator, owned.id, owned);
    }

    /// 只读访问已注册的 Agent，给上层（CLI 打印、ACP 通知）看记录用。
    pub fn getAgent(self: *Scheduler, agent_id: u64) ?*const Agent {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        return self.agents.get(agent_id);
    }

    pub fn getAgentMut(self: *Scheduler, agent_id: u64) ?*Agent {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        return self.agents.get(agent_id);
    }

    pub fn agentSnapshot(self: *Scheduler, agent_id: u64) ?AgentSnapshot {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        const agent = self.agents.get(agent_id) orelse return null;
        return agent.snapshot();
    }

    /// 该会话是否有 turn 正在运行。
    pub fn isRunning(self: *Scheduler, agent_id: u64) bool {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        return self.running.contains(agent_id);
    }

    /// 会话准入：同一 Agent 单 turn，全局受 max_concurrent_turns 限制。
    /// 成功后调用方必须在 worker 收尾时 endTurn；turn 内容由 Agent 自己执行与落盘。
    pub fn tryStartAgentTurn(self: *Scheduler, agent_id: u64) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);

        const agent = self.agents.get(agent_id) orelse return error.AgentNotFound;
        if (self.running.contains(agent_id) or agent.state != .idle) return error.Busy;
        if (self.running.count() >= self.max_concurrent_turns) return error.Busy;
        _ = agent.beginTurn() catch return error.Busy;
        self.running.put(self.allocator, agent_id, {}) catch |err| {
            agent.abortTurn(.{ .failed = "turn registry" });
            return err;
        };
        // 压缩策略统一由调度层注入；Agent 不感知配置来源。
        agent.context_options = self.context_options;
    }

    /// worker 收尾：释放该会话的全局槽。Agent 的终态已由 runTurn 落定。
    pub fn endTurn(self: *Scheduler, agent_id: u64) void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        _ = self.running.remove(agent_id);
    }

    /// worker 启动失败等准入后的失败路径：回滚 Agent 占用并释放全局槽。
    pub fn abortAgentTurn(self: *Scheduler, agent_id: u64, reason: StopReason) void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.agents.get(agent_id)) |agent| agent.abortTurn(reason);
        _ = self.running.remove(agent_id);
    }

    /// 置位会话当前 turn 的取消位；没有运行中的 turn 返回 false。
    pub fn cancelTurn(self: *Scheduler, agent_id: u64) bool {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        const agent = self.agents.get(agent_id) orelse return false;
        return agent.cancel();
    }

    /// 从磁盘历史恢复 Agent 并注册；已注册则直接返回（幂等）。
    /// CLI 启动用这个：没有历史就是新会话。
    pub fn restore(self: *Scheduler, agent_id: u64) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        return self.restoreLocked(agent_id);
    }

    fn restoreLocked(self: *Scheduler, agent_id: u64) Error!void {
        if (self.agents.contains(agent_id)) return;
        const records = try self.storage.loadHistory(agent_id, self.allocator);
        const ids = self.storage.nextIds(agent_id) catch |err| {
            Storage.freeHistory(self.allocator, records);
            return err;
        };
        var agent = Agent.restore(self.allocator, agent_id, records);
        // seq 是 session 全局单调的：切回旧分支后，另一条分支可能用掉了更大的
        // seq。只用路径 max+1 会撞主键，因此以 nextIds 为准。
        agent.next_id = @max(agent.next_id, ids.seq);
        agent.next_turn_id = @max(agent.next_turn_id, ids.turn);
        agent.meta.archived = self.storage.sessionArchived(agent_id) catch false;
        if (agent.meta.archived) agent.state = .archived;
        try self.registerLocked(agent);
    }

    /// 恢复已保存的会话，空会话也保留其稳定编号。
    pub fn restoreExisting(self: *Scheduler, agent_id: u64) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.agents.contains(agent_id)) return;
        _ = try self.storage.sessionArchived(agent_id);
        try self.restoreLocked(agent_id);
    }

    /// 列出会话（默认按最近活动倒序），过滤条件透传给存储层。
    pub fn listSessions(self: *Scheduler, allocator: std.mem.Allocator, filter: SessionFilter) Error![]SessionSummary {
        return self.storage.listSessions(allocator, filter);
    }

    /// 加载任意会话的历史（不注册 Agent）。UI 只读历史时用，不产生内存态。
    pub fn loadHistory(self: *Scheduler, agent_id: u64, allocator: std.mem.Allocator) Error![]Record {
        return self.storage.loadHistory(agent_id, allocator);
    }

    pub fn renameSession(self: *Scheduler, agent_id: u64, title: []const u8) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.running.contains(agent_id)) return error.Busy;
        try self.storage.renameSession(agent_id, title);
        if (self.agents.get(agent_id)) |agent| try agent.setTitle(title);
    }

    pub fn acknowledgeSession(self: *Scheduler, agent_id: u64) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.running.contains(agent_id)) return error.Busy;
        try self.storage.acknowledgeSession(agent_id);
        if (self.agents.get(agent_id)) |agent| agent.acknowledge();
    }

    /// 归档/恢复只影响持久化标记；运行中的会话由 running 集合拒绝。
    pub fn setArchived(self: *Scheduler, agent_id: u64, archived: bool) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.running.contains(agent_id)) return error.Busy;
        if (self.agents.get(agent_id)) |agent| {
            if (archived and agent.state != .idle and agent.state != .archived) return error.Busy;
            if (!archived and agent.state != .archived and agent.state != .idle) return error.Busy;
        }
        try self.storage.setArchived(agent_id, archived);
        if (self.agents.get(agent_id)) |agent| agent.setArchived(archived);
    }

    /// 置顶/取消置顶只影响列表顺序，不改会话内容。
    pub fn setPinned(self: *Scheduler, agent_id: u64, pinned: bool) Error!void {
        try self.storage.setPinned(agent_id, pinned);
    }

    pub fn isArchived(self: *Scheduler, agent_id: u64) Error!bool {
        return self.storage.sessionArchived(agent_id);
    }

    /// 删除已归档会话：先删存储，再清掉可能残留的内存 Agent 与 cwd。
    /// 顺序反过来会在存储失败时丢失内存态，导致会话仍可 prompt 但历史没了。
    pub fn deleteSession(self: *Scheduler, agent_id: u64) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.running.contains(agent_id)) return error.Busy;
        try self.storage.deleteSession(agent_id);

        if (self.agents.fetchRemove(agent_id)) |entry| {
            entry.value.deinit();
            self.allocator.destroy(entry.value);
        }
    }

    pub fn listWorkspaces(self: *Scheduler, allocator: std.mem.Allocator) Error![]WorkspaceInfo {
        return self.storage.listWorkspaces(allocator);
    }

    pub fn ensureWorkspace(self: *Scheduler, path: []const u8, title: ?[]const u8) Error!WorkspaceInfo {
        return self.storage.ensureWorkspace(path, title);
    }

    /// 新建一个空 Agent 并注册，返回它的 id。
    /// 跳过已注册或已保存的会话，避免重启后复用空会话编号。
    pub fn create(self: *Scheduler) Error!u64 {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);

        var agent_id = self.next_agent_id;
        while (true) {
            const persisted = if (self.storage.sessionArchived(agent_id)) |_| true else |err| switch (err) {
                error.SessionNotFound => false,
                else => return err,
            };
            const taken = self.agents.contains(agent_id) or persisted or try self.storage.hasHistory(agent_id);
            if (!taken) {
                try self.registerLocked(Agent{ .id = agent_id, .allocator = self.allocator });
                self.next_agent_id = if (agent_id == std.math.maxInt(u64)) agent_id else agent_id + 1;
                return agent_id;
            }
            // 从 1 到 maxInt 都占满了才放弃；maxInt 本身也可以是合法 id。
            if (agent_id == std.math.maxInt(u64)) return error.IdSpaceExhausted;
            agent_id += 1;
        }
    }

    /// 单线程路径（CLI/ACP/测试）的 turn 入口：解析 Agent 后交给它执行并落盘。
    /// 多线程产品在准入时拿到 Agent 指针，直接调用 `Agent.runTurn`，不再查 map。
    pub fn runTurn(self: *Scheduler, agent_id: u64, input: []const u8, observer: Observer, control: Control) Error!@import("agent.zig").Turn {
        self.mutex.lockUncancelable(self.io);
        const agent = self.agents.get(agent_id) orelse {
            self.mutex.unlock(self.io);
            return error.AgentNotFound;
        };
        const model = self.model orelse {
            self.mutex.unlock(self.io);
            return error.ModelUnavailable;
        };
        // cwd 可能在别的线程被 setCwd 替换，复制一份再离开锁。
        const cwd = self.allocator.dupe(u8, agent.cwd orelse ".") catch |err| {
            self.mutex.unlock(self.io);
            return err;
        };
        self.mutex.unlock(self.io);
        defer self.allocator.free(cwd);
        return agent.runTurn(model, self.tools, input, observer, control, .{ .io = self.io, .cwd = cwd });
    }
};

// ---- 测试 ----

fn unusedRequest(context: *anyopaque, allocator: std.mem.Allocator, request: Model.Request) Model.CallError!Model.Response {
    _ = context;
    _ = allocator;
    _ = request;
    return error.Failed;
}

fn testStorage(tmp: *std.testing.TmpDir) !Storage {
    const path = try std.fs.path.resolve(std.testing.allocator, &.{ std.testing.TmpDir.parent_dir_path, tmp.sub_path[0..], "sessions.db" });
    defer std.testing.allocator.free(path);
    return Storage.open(std.testing.allocator, std.testing.io, path);
}

test "create：跳过已注册和已有历史的 id" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    var storage = try testStorage(&tmp);
    defer storage.deinit();

    // agent 1 已有 entries，agent 2 已被注册，所以新会话从 3 开始。
    const records = [_]Record{
        .{ .id = 1, .parent_id = null, .turn_id = 1, .part = .{ .input = "hi" } },
    };
    try storage.appendTurn(1, &records);

    const model: Model = .{ .context = undefined, .request_fn = unusedRequest };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, &.{});
    defer scheduler.deinit();
    try scheduler.register(Agent{ .id = 2, .allocator = std.testing.allocator });

    try std.testing.expectEqual(@as(u64, 3), try scheduler.create());
    try std.testing.expectEqual(@as(u64, 4), try scheduler.create());
}

test "runTurn：把调度层的压缩配置注入 Agent" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    var storage = try testStorage(&tmp);
    defer storage.deinit();

    const model: Model = .{ .context = undefined, .request_fn = unusedRequest };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, &.{});
    defer scheduler.deinit();

    scheduler.context_options = .{ .window_tokens = 4_096, .thresholds = .{ .budget_reduce = 0.65 } };

    const agent_id = try scheduler.create();
    try scheduler.tryStartAgentTurn(agent_id);
    _ = scheduler.runTurn(agent_id, "hi", .{}, .{}) catch {};
    scheduler.endTurn(agent_id);

    const agent = scheduler.getAgent(agent_id).?;
    try std.testing.expectEqual(@as(usize, 4_096), agent.context_options.window_tokens);
    try std.testing.expectEqual(@as(f32, 0.65), agent.context_options.thresholds.budget_reduce);
}

test "restore：rewind 后从全局 next seq 继续，不撞旧分支" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    var storage = try testStorage(&tmp);
    defer storage.deinit();

    const first = [_]Record{
        .{ .id = 1, .parent_id = null, .turn_id = 1, .part = .{ .input = "a" } },
        .{ .id = 2, .parent_id = 1, .turn_id = 1, .part = .{ .assistant = "b" } },
        .{ .id = 3, .parent_id = 2, .turn_id = 1, .part = .{ .turn_end = .completed } },
    };
    try storage.appendTurn(1, &first);

    const old_branch = [_]Record{
        .{ .id = 4, .parent_id = 3, .turn_id = 2, .part = .{ .input = "old" } },
        .{ .id = 5, .parent_id = 4, .turn_id = 2, .part = .{ .turn_end = .completed } },
    };
    try storage.appendTurn(1, &old_branch);
    _ = try storage.rewind(1, 3, "test");

    const model: Model = .{ .context = undefined, .request_fn = unusedRequest };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, &.{});
    defer scheduler.deinit();
    try scheduler.restore(1);

    // 路径 max 是 3，但旧分支已经用掉 4/5；恢复必须从 6 开始。
    const restored = scheduler.getAgent(1).?;
    try std.testing.expectEqual(@as(u64, 6), restored.next_id);
    try std.testing.expectEqual(@as(u64, 3), restored.next_turn_id);

    const turn = try scheduler.runTurn(1, "after rewind", .{}, .{});
    switch (turn.reason) {
        .failed => {},
        else => return error.TestUnexpectedResult,
    }

    const loaded = try storage.loadHistory(1, std.testing.allocator);
    defer Storage.freeHistory(std.testing.allocator, loaded);
    try std.testing.expectEqual(@as(usize, 5), loaded.len);
    try std.testing.expectEqual(@as(u64, 3), loaded[2].id);
    try std.testing.expectEqual(@as(u64, 6), loaded[3].id);
    try std.testing.expectEqual(@as(?u64, 3), loaded[3].parent_id);
    try std.testing.expectEqualStrings("after rewind", loaded[3].part.input);
}

test "runTurn：append 失败后保留 session 全局 next_id" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    var storage = try testStorage(&tmp);
    defer storage.deinit();

    const first = [_]Record{
        .{ .id = 1, .parent_id = null, .turn_id = 1, .part = .{ .input = "a" } },
        .{ .id = 2, .parent_id = 1, .turn_id = 1, .part = .{ .assistant = "b" } },
        .{ .id = 3, .parent_id = 2, .turn_id = 1, .part = .{ .turn_end = .completed } },
    };
    try storage.appendTurn(1, &first);
    const old_branch = [_]Record{
        .{ .id = 4, .parent_id = 3, .turn_id = 2, .part = .{ .input = "old" } },
        .{ .id = 5, .parent_id = 4, .turn_id = 2, .part = .{ .turn_end = .completed } },
    };
    try storage.appendTurn(1, &old_branch);
    _ = try storage.rewind(1, 3, "test");

    const model: Model = .{ .context = undefined, .request_fn = unusedRequest };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, &.{});
    defer scheduler.deinit();
    try scheduler.restore(1);

    // 让 turn_id=3 的第一次插入失败，模拟 DbBusy/磁盘错误。
    try storage.conn.exec(
        "CREATE TRIGGER fail_turn3 BEFORE INSERT ON entries WHEN NEW.turn_id = 3 " ++
            "BEGIN SELECT RAISE(ABORT, 'boom'); END",
    );
    try std.testing.expectError(error.DbExecFailed, scheduler.runTurn(1, "fail", .{}, .{}));
    try storage.conn.exec("DROP TRIGGER fail_turn3");

    const agent = scheduler.getAgent(1).?;
    try std.testing.expectEqual(@as(u64, 6), agent.next_id);
    try std.testing.expectEqual(@as(u64, 3), agent.next_turn_id);

    _ = try scheduler.runTurn(1, "after failure", .{}, .{});
    const loaded = try storage.loadHistory(1, std.testing.allocator);
    defer Storage.freeHistory(std.testing.allocator, loaded);
    try std.testing.expectEqual(@as(usize, 5), loaded.len);
    try std.testing.expectEqual(@as(u64, 6), loaded[3].id);
    try std.testing.expectEqualStrings("after failure", loaded[3].part.input);
}

test "tryStartAgentTurn：并发上限可配置，同一 Agent 仍互斥" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    var storage = try testStorage(&tmp);
    defer storage.deinit();

    const model: Model = .{ .context = undefined, .request_fn = unusedRequest };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, &.{});
    defer scheduler.deinit();
    scheduler.max_concurrent_turns = 2;

    const first = try scheduler.create();
    const second = try scheduler.create();
    const third = try scheduler.create();

    try scheduler.tryStartAgentTurn(first);
    try scheduler.tryStartAgentTurn(second);
    // 同一 Agent 不能有两个 turn。
    try std.testing.expectError(error.Busy, scheduler.tryStartAgentTurn(first));
    // 全局上限已满。
    try std.testing.expectError(error.Busy, scheduler.tryStartAgentTurn(third));

    scheduler.endTurn(first);
    try scheduler.tryStartAgentTurn(third);
    scheduler.endTurn(second);
    scheduler.endTurn(third);
}

test "两个会话并发执行 turn：两个线程各自落盘" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    var storage = try testStorage(&tmp);
    defer storage.deinit();

    const model: Model = .{ .context = undefined, .request_fn = unusedRequest };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, &.{});
    defer scheduler.deinit();
    scheduler.max_concurrent_turns = 2;

    const first = try scheduler.create();
    const second = try scheduler.create();
    try scheduler.tryStartAgentTurn(first);
    try scheduler.tryStartAgentTurn(second);

    const Runner = struct {
        fn run(s: *Scheduler, id: u64) void {
            _ = s.runTurn(id, "hi", .{}, .{}) catch {};
            s.endTurn(id);
        }
    };
    const one = try std.Thread.spawn(.{}, Runner.run, .{ &scheduler, first });
    const two = try std.Thread.spawn(.{}, Runner.run, .{ &scheduler, second });
    one.join();
    two.join();

    // 两个会话的 turn 都通过共享 Storage 落盘，互不覆盖。
    for ([_]u64{ first, second }) |id| {
        const history = try storage.loadHistory(id, std.testing.allocator);
        defer Storage.freeHistory(std.testing.allocator, history);
        try std.testing.expect(history.len > 0);
    }
}

test "tryStartAgentTurn：同一 Agent 二次准入 Busy，abort 后恢复" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    var storage = try testStorage(&tmp);
    defer storage.deinit();

    const model: Model = .{ .context = undefined, .request_fn = unusedRequest };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, &.{});
    defer scheduler.deinit();
    const agent_id = try scheduler.create();

    try scheduler.tryStartAgentTurn(agent_id);
    try std.testing.expectError(error.Busy, scheduler.tryStartAgentTurn(agent_id));
    scheduler.abortAgentTurn(agent_id, .cancelled);
    try std.testing.expectEqual(AgentState.idle, scheduler.getAgent(agent_id).?.state);
    try scheduler.tryStartAgentTurn(agent_id);
    scheduler.endTurn(agent_id);
}
