//! 嵌入式 Harness：持有会话、模型执行与本地 profile，协议适配器只调用公开方法。
const std = @import("std");
const Model = @import("model.zig");
const StorageModule = @import("storage/root.zig");
const ProfileModule = StorageModule.profiles;
const ProfileStore = ProfileModule.Store;
const Storage = StorageModule.Storage;
const Context = @import("context/root.zig");
const AgentRuntime = @import("runtime/agent.zig");
const Scheduler = @import("runtime/scheduler.zig").Scheduler;

pub const Error = std.mem.Allocator.Error || Storage.Error || Scheduler.Error || ProfileModule.Error || error{
    Busy,
    InvalidProfile,
    InvalidSession,
    InvalidPath,
    Conflict,
};

pub const Config = struct {
    database_path: []const u8,
    cwd: []const u8,
    home_dir: ?[]const u8 = null,
    tools: []const @import("tool/root.zig").Tool = &.{},
    model: Model.OpenAiConfig = .{ .base_url = "", .api_key = "", .model = "" },
    context_options: Context.Options = .initial,
    /// 同时运行的 turn 上限；1 保持旧的单 turn 行为。
    max_concurrent_turns: u32 = 1,
};

pub const Status = struct {
    enabled: bool,
    active: bool,
    session_id: ?u64,
};

/// 一个运行中 turn 的共享控制面：取消位与它独占的模型客户端。
/// 由 PreparedTurn 持有，host 的 turns map 只借用，turn 收尾后移除。
pub const TurnSlot = struct {
    cancel: std.atomic.Value(bool) = .init(false),
    model: *Model.OpenAiModel,
};

pub const PreparedTurn = struct {
    id: u64,
    arena: std.heap.ArenaAllocator,
    config: Model.RequestConfig,
    agent: *AgentRuntime.Agent,
    slot: *TurnSlot,
};

/// 进程内 Harness 的所有者：存储、模型执行与会话操作都由这里编排。
/// 每个 turn 在 worker 上运行，共享面只有 turns map（host mutex 下）。
pub const Runtime = struct {
    allocator: std.mem.Allocator,
    io: std.Io,
    storage: Storage,
    scheduler: Scheduler,
    profiles: ProfileStore,
    cwd: []u8,
    home_dir: []u8,
    base_url: []u8,
    api_key: []u8,
    model_name: []u8,
    mutex: std.Io.Mutex = .init,
    idle: std.Io.Condition = .init,
    /// 运行中的会话 → 本 turn 的控制面；只在 mutex 下读写。
    turns: std.AutoHashMapUnmanaged(u64, *TurnSlot) = .empty,
    closing: bool = false,

    // ── 生命周期 ─────────────────────────────────────────
    pub fn init(allocator: std.mem.Allocator, io: std.Io, config: Config) !*Runtime {
        const self = try allocator.create(Runtime);
        errdefer allocator.destroy(self);

        const cwd = try allocator.dupe(u8, config.cwd);
        errdefer allocator.free(cwd);
        const home_dir = try allocator.dupe(u8, config.home_dir orelse config.cwd);
        errdefer allocator.free(home_dir);
        var storage = try Storage.open(allocator, io, config.database_path);
        errdefer storage.deinit();
        const base_url = try allocator.dupe(u8, config.model.base_url);
        errdefer allocator.free(base_url);
        const api_key = try allocator.dupe(u8, config.model.api_key);
        errdefer allocator.free(api_key);
        const model_name = try allocator.dupe(u8, config.model.model);
        errdefer allocator.free(model_name);

        self.* = .{
            .allocator = allocator,
            .io = io,
            .storage = storage,
            .scheduler = undefined,
            .profiles = .{ .storage = &self.storage },
            .cwd = cwd,
            .home_dir = home_dir,
            .base_url = base_url,
            .api_key = api_key,
            .model_name = model_name,
        };
        self.scheduler = Scheduler.init(allocator, io, &self.storage, null, config.tools);
        self.scheduler.context_options = config.context_options;
        self.scheduler.max_concurrent_turns = config.max_concurrent_turns;
        return self;
    }

    /// 停止接收 turn，取消所有运行中的 turn，然后释放借用的运行时资源。
    pub fn deinit(self: *Runtime) void {
        self.mutex.lockUncancelable(self.io);
        self.closing = true;
        var slots = self.turns.valueIterator();
        while (slots.next()) |slot| {
            slot.*.cancel.store(true, .release);
            slot.*.model.cancel();
        }
        while (self.turns.count() > 0) self.idle.waitUncancelable(self.io, &self.mutex);
        self.turns.deinit(self.allocator);
        self.mutex.unlock(self.io);

        self.scheduler.deinit();
        self.storage.deinit();
        self.allocator.free(self.cwd);
        self.allocator.free(self.home_dir);
        self.allocator.free(self.base_url);
        self.allocator.free(self.api_key);
        self.allocator.free(self.model_name);
        self.allocator.destroy(self);
    }

    pub fn status(self: *Runtime) Status {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        var keys = self.turns.keyIterator();
        const first: ?u64 = if (keys.next()) |key| key.* else null;
        return .{ .enabled = true, .active = first != null, .session_id = first };
    }

    /// 该会话是否有 turn 正在运行；会话列表的状态投影用它。
    pub fn isRunning(self: *Runtime, id: u64) bool {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        return self.turns.contains(id);
    }

    // ── profile 与模型 ───────────────────────────────────
    pub fn listModels(self: *Runtime, allocator: std.mem.Allocator) ProfileModule.Error!ProfileModule.Catalog {
        return self.profiles.list(allocator);
    }

    pub fn saveProfile(self: *Runtime, allocator: std.mem.Allocator, profile: ProfileModule.ProfileSave) ProfileModule.Error!void {
        return self.profiles.saveProfile(allocator, profile);
    }

    pub fn saveModel(self: *Runtime, allocator: std.mem.Allocator, model_config: ProfileModule.ModelSave) ProfileModule.Error!void {
        return self.profiles.saveModel(allocator, model_config);
    }

    pub fn selectModel(self: *Runtime, selection: ProfileModule.ModelSelect) ProfileModule.Error!void {
        return self.profiles.selectModel(selection);
    }

    pub fn importProfile(self: *Runtime, allocator: std.mem.Allocator, profile: ProfileModule.ProfileImport) ProfileModule.Error!bool {
        return self.profiles.importProfile(allocator, profile);
    }

    pub fn discoverModels(self: *Runtime, allocator: std.mem.Allocator, profile_key: []const u8) ![]const []const u8 {
        const credentials = try self.profiles.credentials(allocator, profile_key);
        return @import("model_discovery.zig").fetch(allocator, self.io, credentials);
    }

    // ── 会话与工作区 ────────────────────────────────────
    pub fn createSession(self: *Runtime, cwd: ?[]const u8, title: ?[]const u8) Error!u64 {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.closing) return error.Busy;

        if (cwd) |path| if (!std.fs.path.isAbsolute(path)) return error.InvalidPath;
        const id = try self.scheduler.create();
        const session_cwd = cwd orelse self.cwd;
        try self.scheduler.setCwd(id, session_cwd);
        if (title) |value| if (value.len > 0) try self.scheduler.renameSession(id, value);
        return id;
    }

    pub fn loadSession(self: *Runtime, id: u64) Error!void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        if (self.closing) return error.Busy;
        try self.scheduler.restoreExisting(id);
    }

    pub fn listSessions(self: *Runtime, allocator: std.mem.Allocator, filter: StorageModule.SessionFilter) Error![]StorageModule.SessionSummary {
        return self.scheduler.listSessions(allocator, filter);
    }

    pub fn loadHistory(self: *Runtime, id: u64, allocator: std.mem.Allocator) Error![]AgentRuntime.Record {
        return self.scheduler.loadHistory(id, allocator);
    }

    pub fn renameSession(self: *Runtime, id: u64, title: []const u8) Error!void {
        try self.lockSession(id);
        defer self.mutex.unlock(self.io);
        try self.scheduler.renameSession(id, title);
    }

    pub fn acknowledgeSession(self: *Runtime, id: u64) Error!void {
        try self.lockSession(id);
        defer self.mutex.unlock(self.io);
        try self.scheduler.acknowledgeSession(id);
    }

    pub fn setArchived(self: *Runtime, id: u64, archived: bool) Error!void {
        try self.lockSession(id);
        defer self.mutex.unlock(self.io);
        try self.scheduler.setArchived(id, archived);
    }

    pub fn setPinned(self: *Runtime, id: u64, pinned: bool) Error!void {
        try self.scheduler.setPinned(id, pinned);
    }

    pub fn isArchived(self: *Runtime, id: u64) Error!bool {
        return self.scheduler.isArchived(id);
    }

    pub fn deleteSession(self: *Runtime, id: u64) Error!void {
        try self.lockSession(id);
        defer self.mutex.unlock(self.io);
        self.scheduler.deleteSession(id) catch |err| return err;
    }

    pub fn listWorkspaces(self: *Runtime, allocator: std.mem.Allocator) Error![]StorageModule.WorkspaceInfo {
        return self.scheduler.listWorkspaces(allocator);
    }

    pub fn ensureWorkspace(self: *Runtime, path: []const u8, title: ?[]const u8) Error!StorageModule.WorkspaceInfo {
        if (!std.fs.path.isAbsolute(path)) return error.InvalidPath;
        return self.scheduler.ensureWorkspace(path, title);
    }

    pub fn listDirectories(self: *Runtime, allocator: std.mem.Allocator, path: ?[]const u8) !@import("workspace.zig").Listing {
        return @import("workspace.zig").list(allocator, self.io, self.home_dir, path);
    }

    // ── turn 准入与执行 ─────────────────────────────────
    /// 在返回 HTTP 响应前完成校验与准入，返回值由 runPrepared 或 abortPrepared 接管。
    pub fn prepareTurn(
        self: *Runtime,
        id: u64,
        cwd: ?[]const u8,
        profile_key: []const u8,
        model_name: []const u8,
        thinking: []const u8,
    ) Error!PreparedTurn {
        if (cwd) |path| if (!std.fs.path.isAbsolute(path)) return error.InvalidPath;
        var arena = std.heap.ArenaAllocator.init(self.allocator);
        errdefer arena.deinit();
        const allocator = arena.allocator();
        const catalog = if (profile_key.len == 0 or model_name.len == 0 or thinking.len == 0)
            try self.profiles.list(allocator)
        else
            null;
        const effective_profile = if (profile_key.len > 0) profile_key else if (catalog) |value| value.selected.profile_key else "";
        const effective_model = if (model_name.len > 0) model_name else if (catalog) |value| value.selected.model else "";
        const effective_thinking = if (thinking.len > 0) thinking else if (catalog) |value| value.selected.thinking else "off";
        const request_config = try self.profiles.resolveRequest(
            allocator,
            effective_profile,
            effective_model,
            effective_thinking,
        );

        // 每个 turn 独占一个模型客户端：OpenAiModel 的 arena、连接与取消位
        // 都不可重入，并发 turn 不能共用。
        const model_ptr = try self.allocator.create(Model.OpenAiModel);
        errdefer self.allocator.destroy(model_ptr);
        model_ptr.* = Model.OpenAiModel.init(self.allocator, self.io, .{
            .base_url = self.base_url,
            .api_key = self.api_key,
            .model = self.model_name,
        });
        errdefer model_ptr.deinit();
        const slot = try self.allocator.create(TurnSlot);
        errdefer self.allocator.destroy(slot);
        slot.* = .{ .model = model_ptr };

        self.mutex.lockUncancelable(self.io);
        if (self.closing or self.turns.contains(id)) {
            self.mutex.unlock(self.io);
            return error.Busy;
        }
        self.scheduler.restoreExisting(id) catch |err| {
            self.mutex.unlock(self.io);
            return err;
        };
        const archived = self.scheduler.isArchived(id) catch |err| {
            self.mutex.unlock(self.io);
            return err;
        };
        if (archived) {
            self.mutex.unlock(self.io);
            return error.Conflict;
        }
        if (cwd) |path| self.scheduler.setCwd(id, path) catch |err| {
            self.mutex.unlock(self.io);
            return err;
        };
        self.scheduler.tryStartAgentTurn(id) catch |err| {
            self.mutex.unlock(self.io);
            return err;
        };
        self.turns.put(self.allocator, id, slot) catch |err| {
            self.scheduler.abortAgentTurn(id, .{ .failed = "turn registry" });
            self.mutex.unlock(self.io);
            return err;
        };
        const agent = self.scheduler.getAgentMut(id) orelse {
            _ = self.turns.remove(id);
            self.scheduler.abortAgentTurn(id, .{ .failed = "agent missing" });
            self.mutex.unlock(self.io);
            return error.InvalidSession;
        };
        self.mutex.unlock(self.io);

        return .{ .id = id, .arena = arena, .config = request_config, .agent = agent, .slot = slot };
    }

    pub fn runPrepared(self: *Runtime, prepared: *PreparedTurn, text: []const u8, observer: AgentRuntime.Observer) Error!AgentRuntime.Turn {
        defer self.releaseTurn(prepared);
        const agent = prepared.agent;
        const model = prepared.slot.model.model();
        return agent.runTurn(&model, self.scheduler.tools, text, observer, .{
            .cancel = &prepared.slot.cancel,
            .model_config = prepared.config,
        }, .{ .io = self.io, .cwd = agent.cwd orelse "." });
    }

    pub fn abortPrepared(self: *Runtime, prepared: *PreparedTurn) void {
        self.scheduler.abortAgentTurn(prepared.id, .cancelled);
        self.releaseTurn(prepared);
    }

    pub fn prompt(self: *Runtime, id: u64, cwd: ?[]const u8, text: []const u8, profile_key: []const u8, model_name: []const u8, thinking: []const u8, observer: AgentRuntime.Observer) Error!AgentRuntime.Turn {
        var prepared = try self.prepareTurn(id, cwd, profile_key, model_name, thinking);
        return self.runPrepared(&prepared, text, observer);
    }

    /// worker 收尾：释放会话槽与 turn 独占资源，再唤醒等待关闭的线程。
    fn releaseTurn(self: *Runtime, prepared: *PreparedTurn) void {
        // self 可能在 deinit 里被另一个线程销毁：先把 allocator 复制出来，
        // 解锁后只使用本地副本和 prepared 自己独占的资源。
        const allocator = self.allocator;
        self.mutex.lockUncancelable(self.io);
        _ = self.turns.remove(prepared.id);
        // 先在 host mutex 内释放调度槽：deinit 等到计数归零后就不会再碰
        // scheduler，而 worker 剩下的只是释放自己独占的资源。
        self.scheduler.endTurn(prepared.id);
        self.idle.broadcast(self.io);
        self.mutex.unlock(self.io);

        prepared.slot.model.deinit();
        allocator.destroy(prepared.slot.model);
        allocator.destroy(prepared.slot);
        prepared.arena.deinit();
    }
    pub fn cancel(self: *Runtime, id: u64) Error!bool {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        const slot = self.turns.get(id) orelse return false;
        slot.cancel.store(true, .release);
        slot.model.cancel();
        return true;
    }

    /// 只在目标会话没有运行中 turn 时持锁返回，供元数据操作使用。
    fn lockSession(self: *Runtime, id: u64) error{Busy}!void {
        self.mutex.lockUncancelable(self.io);
        if (self.closing or self.turns.contains(id)) {
            self.mutex.unlock(self.io);
            return error.Busy;
        }
    }
};
