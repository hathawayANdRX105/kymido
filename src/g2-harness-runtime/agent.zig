//! Agent：会话记录历史 + 驱动它的状态机循环。
//! 分层：上方是状态机与记录类型，中间是 Agent 本体，下方是工具调度与记录拷贝
//! 的辅助函数。Storage 与 Model 只读写这些类型，不驱动循环。
//!
//! 完成分类与上游断开恢复（与边界层契约对齐）：
//! - 普通工具循环不设总预算；只有「连续协议纠正」与「连续上游瞬断重试」有界。
//! - complete_task 是 Agent 边界注入的唯一控制工具（应用注册表为空也恰好一次）：
//!   它是回合的显式终止声明：最终报告放在同响应正文，或写在更早的纯文本
//!   响应里由 complete_task 定稿；turn 收尾为 completed，不再发第二次请求。
//! - 上游失败 typed 分类：瞬断/不完整/截断有界重试并广播 response_reset；
//!   失败/被拒响应从不落盘、从不派发工具；协议纠正耗尽收尾为 final_missing。
//! - 纠正通过下一请求的 system 提醒传达，不伪造用户消息或改写历史。

const std = @import("std");
const builtin = @import("builtin");
const types = @import("core").harness_types;
const Tool = types.Tool;
const Model = types.Model;
const model_contract = types.model_contract;
const Context = @import("harness_context");
const Storage = @import("harness_storage").Storage;

/// 发给模型的系统提示词。
const system_prompt: []const u8 = "You are a helpful coding agent. The turn ends only when you call complete_task, exactly once. Put the final report in the text of that same response and call no other tool there. If you already wrote the final report in a previous message, call complete_task with no extra text.";

// ---- 完成控制 ----

/// 完成控制工具的注册名。Agent 边界注入，应用注册表出现同名时剔除后注入一份。
pub const complete_task_name: []const u8 = "complete_task";

/// 缺省 schema：无参数。complete_task 是回合终止声明：报告在同响应正文，
/// 或已在更早的纯文本响应中给出。
const complete_task_parameters: Tool.Parameters = .{};

/// 缺省描述。应用注册表自带同名工具时优先用它的描述。
const complete_task_description: []const u8 =
    \\Terminate the turn. Call this exactly once, when the task is
    \\finished. Write the final report in the same response's text, or
    \\call it with no extra text when the report was already written.
    \\No further model request follows this call.
;

/// 连续协议纠正上限：完成语义错误（漏调完成、混批、参数非法、纯文本未走
/// 终止协议、缺最终报告）达到该次数后收尾为 final_missing，不再无限提醒。
pub const max_protocol_corrections: usize = 3;

/// 连续上游瞬断重试上限（不完整流/读失败/连接重置/超时/截断）。
/// 取消、OOM、鉴权类与协议类永久失败不重试，直接 failed。
pub const max_transient_retries: usize = 3;

/// 下一请求附加的 system 提醒，不持久化成用户输入。
const reminder_final_missing: []const u8 = "[system] The final report is missing. Write the report and call complete_task in the same response, or call complete_task now if you already wrote it.";
const reminder_batch_rejected: []const u8 = "[system] complete_task must be the only tool call in its response. The mixed batch was rejected with no side effects. Call complete_task alone when the task is fully done.";

// ---- 共享契约：停止原因、状态、事件、记录与控制 ----

pub const StopReason = types.record.StopReason;
pub const AgentState = types.record.AgentState;
pub const AgentEvent = types.record.AgentEvent;
pub const ActiveTurn = types.record.ActiveTurn;
pub const SessionMeta = types.record.SessionMeta;
pub const Snapshot = types.record.Snapshot;
pub const Summary = types.record.Summary;
pub const Part = types.record.Part;
pub const Record = types.record.Record;
pub const ToolEvent = types.record.ToolEvent;
pub const ToolObserver = types.record.ToolObserver;
pub const Observer = types.record.Observer;
pub const Control = types.record.Control;
pub const deinitPart = types.record.deinitPart;
pub const deepDupePart = types.record.deepDupePart;

/// 候选最终汇报的定位信息；正文由对应的 assistant 记录持有。
const Candidate = struct {
    seq: u64,
};

/// run 循环的上下文。它不是 FSM 状态，状态在 Agent 上。
/// 只装循环携带的临时量：turn 序号、回滚基线、结局原因、input 是否落盘、
/// 当前响应与完成握手的推进状态。响应内存在这里持有，turn 结束后释放。
const TurnCtx = struct {
    allocator: std.mem.Allocator,
    io: std.Io,
    turn_id: u64,
    started_at: i64,
    start_len: usize,
    terminal: ?StopReason = null,
    has_input: bool = false,
    /// 被扣住的候选最终汇报：最近一次纯文本响应。它已作为 assistant 记录
    /// 进入历史（真实输出，token 照常计入后续请求），只是还没发给客户端；
    /// complete_task 到达时把该记录就地定稿为 final 再发送。
    candidate: ?Candidate = null,
    /// 本 turn 请求工具表，含唯一的 complete_task；由 run 释放。
    sent_tools: []const Tool = &.{},
    reminder: ?[]const u8 = null,
    /// 连续协议纠正次数与连续上游瞬断重试次数，各自独立计数。
    corrections: usize = 0,
    retries: usize = 0,
    /// turn 内单调递增的模型尝试 id，从 1 开始，每次建模请求前递增。
    attempt: u32 = 0,
    response: ?Model.Response = null,

    fn deinitResponse(self: *TurnCtx) void {
        if (self.response) |response| response.deinit(self.allocator);
        self.response = null;
    }
};

// ---- Agent：记录历史 + 驱动状态机循环 ----

pub const Agent = struct {
    /// 会话 id，与 Storage 的 session 主键一致。
    id: u64,
    /// 会话记录，追加序。热历史在内存，落盘由 Storage 负责。
    records: std.ArrayList(Record) = .empty,
    /// 下一条记录的序号，session 内单调。
    next_id: u64 = 1,
    /// 下一个 turn 的序号。
    next_turn_id: u64 = 1,
    /// 记录内存的分配器。null 时所有写入直接 OutOfMemory。
    allocator: ?std.mem.Allocator = null,
    /// 压缩策略参数，默认值即可，测试注入小窗口验证触发。
    context_options: Context.Options = .initial,
    /// 会话工作目录，由 Scheduler 在 session/new/load 时写入。
    cwd: ?[]u8 = null,
    /// 会话元数据缓存，持久化事实仍以 Storage 为准。
    meta: SessionMeta = .{},
    /// 状态机当前状态。
    state: AgentState = .idle,
    /// 最近一次 turn 的终态，不是 AgentState 的一部分。
    last_outcome: ?StopReason = null,
    /// 当前 turn 载体，非空表示有 turn 正在执行或等待持久化。
    active_turn: ?ActiveTurn = null,
    /// 私有库句柄，由 Scheduler.register 注入；turn 落盘也由 Agent 自己完成。
    storage: ?*Storage = null,

    /// 从已有历史重建会话。records 的所有权转给 Agent。
    pub fn restore(allocator: std.mem.Allocator, id: u64, records: []Record) Agent {
        var next_id: u64 = 1;
        var next_turn: u64 = 1;
        for (records) |record| {
            next_id = nextSeq(next_id, record.id);
            next_turn = nextSeq(next_turn, record.turn_id);
        }

        return .{
            .id = id,
            .records = std.ArrayList(Record).fromOwnedSlice(records),
            .next_id = next_id,
            .allocator = allocator,
            .next_turn_id = next_turn,
        };
    }

    /// 释放记录、cwd 与 title。重复调用安全。
    pub fn deinit(self: *Agent) void {
        const allocator = self.allocator orelse return;

        for (self.records.items) |record| deinitPart(allocator, record.part);
        self.records.deinit(allocator);

        if (self.cwd) |cwd| allocator.free(cwd);
        self.cwd = null;

        if (self.meta.title) |title| allocator.free(title);
        self.meta.title = null;
    }

    /// 设置会话工作目录，替换并释放旧值。
    pub fn setCwd(self: *Agent, cwd: []const u8) !void {
        const allocator = self.allocator orelse return error.OutOfMemory;
        const owned = try allocator.dupe(u8, cwd);
        if (self.cwd) |old| allocator.free(old);
        self.cwd = owned;
    }

    /// 设置会话标题。空串表示清空。
    pub fn setTitle(self: *Agent, title: []const u8) !void {
        const allocator = self.allocator orelse return error.OutOfMemory;
        const owned = if (title.len == 0) null else try allocator.dupe(u8, title);
        if (self.meta.title) |old| allocator.free(old);
        self.meta.title = owned;
    }

    /// 切换归档。归档态禁止开 turn，取消归档时回到 idle。
    pub fn setArchived(self: *Agent, archived: bool) void {
        self.meta.archived = archived;
        if (archived) {
            self.state = .archived;
        } else if (self.state == .archived) {
            self.state = .idle;
        }
    }

    /// 开始一个新 turn。Agent 单并发：只有 idle 能进入 preparing。
    pub fn beginTurn(self: *Agent) !u64 {
        if (self.state != .idle) return error.Busy;
        const turn_id = self.next_turn_id;
        self.next_turn_id += 1;
        self.active_turn = .{ .id = turn_id };
        self.state = .preparing;
        return turn_id;
    }

    /// 持久化成功后回到 idle，并把终态写入 last_outcome。
    pub fn finishTurn(self: *Agent, reason: StopReason) void {
        self.last_outcome = reason;
        self.active_turn = null;
        self.state = .idle;
    }

    /// 持久化失败后也回到 idle，active_turn 必须清空，避免永久 Busy。
    pub fn failPersist(self: *Agent, reason: StopReason) void {
        self.last_outcome = reason;
        self.active_turn = null;
        self.state = .idle;
    }

    /// 置当前 turn 的取消位。没有活动 turn 时返回 false。
    pub fn cancel(self: *Agent) bool {
        if (self.active_turn) |*turn| {
            turn.cancel.store(true, .release);
            return true;
        }
        return false;
    }

    /// 当前 turn 是否已被置取消位。
    pub fn turnCancelled(self: *const Agent) bool {
        if (self.active_turn) |turn| return turn.cancel.load(.acquire);
        return false;
    }

    /// 强制回到 idle，仅用于准入反转。准入成功但 worker 没跑起来时由
    /// Scheduler.abortAgentTurn 调用。run 内部的取消一律走
    /// cancelling→persisting，不经这里。
    pub fn abortTurn(self: *Agent, reason: StopReason) void {
        self.last_outcome = reason;
        self.active_turn = null;
        self.state = .idle;
    }

    /// 清除 last_outcome，表示终态已被上层读取。
    pub fn acknowledge(self: *Agent) void {
        self.last_outcome = null;
    }

    /// 导出状态快照，给观察层读。
    pub fn snapshot(self: *const Agent) Snapshot {
        return .{
            .state = self.state,
            .last_outcome = self.last_outcome,
            .archived = self.meta.archived,
        };
    }

    /// 追加一条记录。内嵌字符串深拷贝为 Agent 所有，记录链到上一条。
    pub fn append(self: *Agent, turn_id: u64, part: Part) std.mem.Allocator.Error!void {
        const allocator = self.allocator orelse return error.OutOfMemory;
        const owned = try deepDupePart(allocator, part);
        errdefer deinitPart(allocator, owned);

        const items = self.records.items;
        const parent_id: ?u64 = if (items.len == 0) null else items[items.len - 1].id;

        const record = Record{
            .id = self.next_id,
            .parent_id = parent_id,
            .turn_id = turn_id,
            .part = owned,
        };
        try self.records.append(allocator, record);
        self.next_id += 1;
    }

    /// 失败时把内存记录回滚到 `len`，保证与磁盘历史一致。
    pub fn rollbackTo(self: *Agent, len: usize) void {
        const allocator = self.allocator orelse return;

        var i = len;
        while (i < self.records.items.len) : (i += 1) {
            deinitPart(allocator, self.records.items[i].part);
        }
        self.records.shrinkRetainingCapacity(len);

        self.next_id = 1;
        self.next_turn_id = 1;
        for (self.records.items) |record| {
            self.next_id = nextSeq(self.next_id, record.id);
            self.next_turn_id = nextSeq(self.next_turn_id, record.turn_id);
        }
    }

    /// 一个 turn：状态机的显式事件循环。
    /// 每轮先做当前状态的工作，工作函数的返回值就是"刚发生了什么"事件，再由
    /// 双层 switch 按状态 × 事件决定下一状态，模型与工具的阻塞调用是各状态的
    /// 工作函数，不另建第二套 Turn 状态。
    pub fn run(
        self: *Agent,
        model: *const Model,
        tools: []const Tool,
        input: []const u8,
        observer: Observer,
        control: Control,
        env: Tool.Env,
    ) StopReason {
        const allocator = self.allocator orelse return .{ .failed = "no allocator" };

        // 主线程可以先通过 Scheduler.tryStartAgentTurn 原子占用 Agent，
        // 直接调用 run 时仍然自行 beginTurn。
        const turn_id = if (self.state == .preparing and self.active_turn != null)
            self.active_turn.?.id
        else
            self.beginTurn() catch |err| return .{ .failed = @errorName(err) };

        var ctx = TurnCtx{
            .allocator = allocator,
            .io = env.io,
            .turn_id = turn_id,
            .started_at = std.Io.Clock.now(.real, env.io).toMilliseconds(),
            .start_len = self.records.items.len,
        };
        defer ctx.deinitResponse();
        defer allocator.free(ctx.sent_tools);

        while (true) {
            // 先做当前状态的事：工作函数的返回值就是"刚发生了什么"。
            const happened: AgentEvent = switch (self.state) {
                .preparing => self.preparing(&ctx, model, input, control, tools),
                .modeling => self.modeling(&ctx, model, tools, observer, control),
                .tooling => self.tooling(&ctx, tools, observer, env, control),
                .cancelling => .turn_stopped,
                .persisting => {
                    const terminal: StopReason = ctx.terminal orelse
                        .{ .failed = "missing terminal reason" };
                    if (ctx.has_input) {
                        self.append(turn_id, .{ .turn_end = terminal }) catch {};
                        self.records.items[self.records.items.len - 1].created_at = std.Io.Clock.now(.real, ctx.io).toMilliseconds();
                    }
                    return terminal;
                },
                .idle, .archived => {
                    return ctx.terminal orelse .{ .failed = "invalid agent state" };
                },
            };

            // 转移矩阵：状态 × 事件 → 下一状态
            //   prepared          preparing → modeling
            //   model_response    modeling → tooling 或 persisting
            //   tool_result       tooling → modeling
            //   cancel_requested  preparing/modeling/tooling → cancelling
            //   turn_stopped      preparing/modeling/tooling/cancelling → persisting
            // model_response 的去向由 has_tool_calls 决定，无工具调用时直奔 persisting。
            // turn_stopped 表示本 turn 到此为止，原因是失败或超限，从任何工作状态直达
            // persisting。cancel_requested 先落在 cancelling，等当前阻塞调用回到安全点
            // 后再以 turn_stopped 收尾。persisting 是循环唯一的出口，它据 ctx.terminal
            // 写 turn_end 并返回，所以工作函数返回终态事件前必须先设好 ctx.terminal。
            // 命中 else 说明工作函数回了违章事件。
            switch (self.state) {
                .preparing => switch (happened) {
                    .prepared => self.state = .modeling,
                    .cancel_requested => self.state = .cancelling,
                    .turn_stopped => self.state = .persisting,
                    else => unreachable,
                },
                .modeling => switch (happened) {
                    .model_response => |response| {
                        self.state = if (response.has_tool_calls) .tooling else .persisting;
                    },
                    .retry => {}, // 留在 modeling，下一次循环重发同一请求
                    .cancel_requested => self.state = .cancelling,
                    .turn_stopped => self.state = .persisting,
                    else => unreachable,
                },
                .tooling => switch (happened) {
                    .tool_result => self.state = .modeling,
                    .cancel_requested => self.state = .cancelling,
                    .turn_stopped => self.state = .persisting,
                    else => unreachable,
                },
                .cancelling => switch (happened) {
                    .turn_stopped => self.state = .persisting,
                    else => unreachable,
                },
                .idle, .archived, .persisting => unreachable,
            }
        }
    }

    /// preparing 的工作：压缩上下文、落 input 记录、定格本 turn 的请求工具表
    /// （complete_task 恰好注入一次）。取消发生在写入记录前时先回滚，再交给
    /// 状态机走 cancelling→persisting，由 has_input 守卫保证不产生空 turn。
    fn preparing(
        self: *Agent,
        ctx: *TurnCtx,
        model: *const Model,
        input: []const u8,
        control: Control,
        tools: []const Tool,
    ) AgentEvent {
        if (control.cancelled() or self.turnCancelled()) {
            self.rollbackTo(ctx.start_len);
            ctx.terminal = .cancelled;
            return .cancel_requested;
        }

        _ = Context.compactIfNeeded(
            ctx.allocator,
            model,
            self,
            ctx.turn_id,
            Context.estimateTokens(input),
            self.context_options,
            control,
        ) catch |err| switch (err) {
            error.Cancelled => {
                self.rollbackTo(ctx.start_len);
                ctx.terminal = .cancelled;
                return .cancel_requested;
            },
            else => blk: {
                std.debug.print("compact: {s}\n", .{@errorName(err)});
                break :blk false;
            },
        };

        self.append(ctx.turn_id, .{ .input = input }) catch |err| {
            ctx.terminal = .{ .failed = @errorName(err) };
            return .turn_stopped;
        };
        self.records.items[self.records.items.len - 1].created_at = ctx.started_at;
        ctx.has_input = true;

        ctx.sent_tools = prepareTools(self.allocator.?, tools) catch |err| {
            ctx.terminal = .{ .failed = @errorName(err) };
            return .turn_stopped;
        };
        // 每个 turn 独立握手，旧 turn 的完成调用不改变本轮阶段。
        return .prepared;
    }

    /// 模型增量是临时观察；完整响应通过分类后才进入历史。
    fn modeling(
        self: *Agent,
        ctx: *TurnCtx,
        model: *const Model,
        tools: []const Tool,
        observer: Observer,
        control: Control,
    ) AgentEvent {
        _ = tools;
        // 任何终局路径（取消、失败、纠正耗尽）都要把扣住的候选作为普通文本交付；
        // 正常完成时候选已在 classify 里定稿或作废，这里为空操作。
        defer if (ctx.terminal != null) self.releaseCandidate(ctx, observer);
        if (control.cancelled() or self.turnCancelled()) {
            ctx.terminal = .cancelled;
            return .cancel_requested;
        }
        ctx.attempt += 1;
        if (observer.model) |sink| sink.emit(.{ .response_start = ctx.attempt });
        // 文本增量先攒起来：分类决定终局后，正文按 text 或 final 一次性发出，
        // 避免流式 text 与落盘 final 指向同一份内容的两段展示。
        var proxy = AttemptSink{ .sink = observer.model, .allocator = ctx.allocator };
        defer proxy.deinit(ctx.allocator);
        const response = model.request(ctx.allocator, .{
            .history = self.records.items,
            .sink = if (observer.model != null) .{ .context = &proxy, .onDelta = AttemptSink.onDelta } else null,
            .cancel = control.cancel,
            .system = system_prompt,
            .reminder = ctx.reminder,
            .tools = ctx.sent_tools,
            .context_options = self.context_options,
            .request_config = control.model_config,
        }) catch |err| {
            self.emitReset(observer, ctx.attempt);
            if (err == error.Cancelled or control.cancelled() or self.turnCancelled()) {
                ctx.terminal = .cancelled;
                return .cancel_requested;
            }
            switch (err) {
                error.IncompleteStream, error.ReadFailed, error.ResponseReset, error.Timeout, error.Truncated, error.UpstreamUnavailable => {
                    ctx.retries += 1;
                    if (ctx.retries < max_transient_retries) return .retry;
                },
                else => {},
            }
            ctx.terminal = .{ .failed = @errorName(err) };
            return .turn_stopped;
        };
        ctx.response = response;
        if (control.cancelled() or self.turnCancelled()) {
            self.emitReset(observer, ctx.attempt);
            ctx.terminal = .cancelled;
            return .cancel_requested;
        }
        ctx.retries = 0;
        // reasoning 与会话协议无关，先交付再分类：被拒尝试随后会被 reset 清掉，
        // held/终止响应也不会丢实时 reasoning。
        proxy.flushReasoning(response);
        const outcome = self.classify(ctx, observer) catch |err| {
            self.emitReset(observer, ctx.attempt);
            ctx.terminal = .{ .failed = @errorName(err) };
            return .turn_stopped;
        };
        // 补未流过的增量：complete_task+报告终局时正文作为 final 上报。
        // held 的正文已被扣住，等 complete_task 定稿；rejected 丢弃整次尝试。
        switch (outcome) {
            .rejected => self.emitReset(observer, ctx.attempt),
            .held => {},
            .accepted, .corrected => {
                if (outcome == .accepted and ctx.terminal != null) {
                    // 终止响应只交付最终报告：complete_task 之后不再跟 reasoning。
                    proxy.flushFinal(response);
                } else {
                    proxy.flush();
                    proxy.finish(response);
                }
            },
        }
        if (ctx.terminal != null) {
            ctx.deinitResponse();
            return .turn_stopped;
        }
        if (outcome != .accepted) {
            ctx.deinitResponse();
            return .retry;
        }
        return .{ .model_response = .{ .has_tool_calls = response.tool_calls.len != 0 } };
    }

    /// tooling 的工作：执行普通工具调用并落结果记录。complete_task 已在
    /// modeling 终止 turn（报告即终止），永远不会进入这里。
    /// 批内调用分组执行：连续的只读工具组成一个并行组，其余（写工具、未找
    /// 到、参数非法）顺序执行并作为屏障；结果永远按调用顺序回收。
    fn tooling(
        self: *Agent,
        ctx: *TurnCtx,
        tools: []const Tool,
        observer: Observer,
        env: Tool.Env,
        control: Control,
    ) AgentEvent {
        const calls = if (ctx.response) |response| response.tool_calls else &.{};
        var index: usize = 0;
        while (index < calls.len) {
            if (control.cancelled() or self.turnCancelled()) {
                ctx.terminal = .cancelled;
                return .cancel_requested;
            }
            // 收集下一段连续只读调用，截断到并行上限。
            var end = index;
            while (end < calls.len and end - index < max_parallel_reads) {
                const call = calls[end];
                const tool = findTool(tools, call.name) orelse break;
                if (tool.risk != .read) break;
                end += 1;
            }
            if (end > index) {
                const group = calls[index..end];
                self.runReadGroup(tools, ctx, group, observer, env) catch |err| {
                    ctx.terminal = .{ .failed = @errorName(err) };
                    return .turn_stopped;
                };
                index = end;
                continue;
            }
            const call = calls[index];
            self.dispatch(tools, ctx.turn_id, call, observer, env) catch |err| {
                ctx.terminal = .{ .failed = @errorName(err) };
                return .turn_stopped;
            };
            index += 1;
        }

        ctx.deinitResponse();
        return .tool_result;
    }

    const max_parallel_reads: usize = 8;

    /// 一次并行调用的回收槽：结果与失败名称由工作线程填充，主线程 join 后
    /// 按调用顺序逐个回收。字段全部 arena/page 分配，不碰 Agent。
    const ReadSlot = struct {
        result: Tool.Result = .{ .call_id = "", .output = "", .failed = false },
        failed_err: bool = false,
        err_name: []const u8 = "",
        /// 参数校验失败的文案，此时工具不得执行。
        invalid: bool = false,
        invalid_message: []const u8 = "",
        /// 已被工作线程（或顺序回退）执行过，回退路径不得重复执行。
        executed: bool = false,
    };

    /// 一组只读调用：并行执行工具本身，串行回收结果。线程只用独立 arena，
    /// 不碰 Agent 的分配器与记录；主线程 join 后把结果拷进会话分配器再发
    /// 事件、落盘，工作线程的内存随 arena 释放。spawn 失败时退回顺序执行，
    /// 结果顺序不变。参数非法的调用不 spawn，按 dispatch 语义回错误文案。
    fn runReadGroup(
        self: *Agent,
        tools: []const Tool,
        ctx: *TurnCtx,
        group: []const Tool.Call,
        observer: Observer,
        env: Tool.Env,
    ) std.mem.Allocator.Error!void {
        for (group) |call| emitTool(observer, .{ .call = call });

        var slots: [max_parallel_reads]ReadSlot = undefined;
        for (&slots) |*slot| slot.* = .{};
        var threads: [max_parallel_reads]std.Thread = undefined;
        var spawned: usize = 0;
        var arenas: [max_parallel_reads]std.heap.ArenaAllocator = undefined;
        for (&arenas) |*arena| arena.* = std.heap.ArenaAllocator.init(std.heap.page_allocator);
        var parallel = group.len <= max_parallel_reads and !builtin.single_threaded;
        if (parallel) {
            for (group, 0..) |call, i| {
                const tool = findTool(tools, call.name) orelse continue;
                const allocator = ctx.allocator;
                if (validateArguments(allocator, tool, call.arguments) catch null) |message| {
                    defer allocator.free(message);
                    slots[i].invalid = true;
                    slots[i].invalid_message = allocator.dupe(u8, message) catch "";
                    continue;
                }
                threads[spawned] = std.Thread.spawn(.{}, readWorker, .{ tool, call, env, &slots[i], &arenas[i] }) catch {
                    parallel = false;
                    break;
                };
                spawned += 1;
                slots[i].executed = true;
            }
        }
        if (!parallel) {
            for (threads[0..spawned]) |*thread| thread.join();
            spawned = 0;
            for (group, 0..) |call, i| {
                const slot = &slots[i];
                if (slot.invalid or slot.executed) continue;
                const tool = findTool(tools, call.name) orelse continue;
                readWorker(tool, call, env, slot, &arenas[i]);
                slot.executed = true;
            }
        } else {
            for (threads[0..spawned]) |*thread| thread.join();
        }

        for (group, 0..) |call, i| {
            defer arenas[i].deinit();
            defer if (slots[i].invalid) ctx.allocator.free(slots[i].invalid_message);
            const slot = &slots[i];
            const allocator = ctx.allocator;
            if (slot.invalid) {
                const result: Tool.Result = .{ .call_id = call.id, .output = slot.invalid_message, .failed = true };
                emitTool(observer, .{ .result = result });
                try self.append(ctx.turn_id, .{ .tool_result = result });
            } else if (slot.failed_err) {
                const output = try std.fmt.allocPrint(allocator, "tool failed: {s}", .{slot.err_name});
                defer allocator.free(output);
                const result: Tool.Result = .{ .call_id = call.id, .output = output, .failed = true };
                emitTool(observer, .{ .result = result });
                try self.append(ctx.turn_id, .{ .tool_result = result });
            } else {
                const owned = try allocator.dupe(u8, slot.result.output);
                defer allocator.free(owned);
                const id = try allocator.dupe(u8, slot.result.call_id);
                defer allocator.free(id);
                const result: Tool.Result = .{ .call_id = id, .output = owned, .failed = slot.result.failed };
                emitTool(observer, .{ .result = result });
                try self.append(ctx.turn_id, .{ .tool_result = result });
            }
        }
    }

    /// 工作线程本体：独立 arena 上 invoke，失败只记名称，不碰主线程内存。
    fn readWorker(
        tool: Tool,
        call: Tool.Call,
        env: Tool.Env,
        slot: *ReadSlot,
        arena: *std.heap.ArenaAllocator,
    ) void {
        const result = tool.invoke(arena.allocator(), call, env) catch |err| {
            slot.failed_err = true;
            slot.err_name = @errorName(err);
            return;
        };
        slot.result = result;
    }

    /// 执行一次工具调用。先给观察者发 call 事件，再把结果事件与记录一起落盘。
    /// 参数先过 schema：模型给错时把错误文本回给它，让它在下一轮纠正，而不是
    /// 让工具实现去猜。校验失败与工具失败都只回写结果，不中断 turn。
    fn dispatch(
        self: *Agent,
        tools: []const Tool,
        turn_id: u64,
        call: Tool.Call,
        observer: Observer,
        env: Tool.Env,
    ) std.mem.Allocator.Error!void {
        const allocator = self.allocator orelse return error.OutOfMemory;

        const tool = findTool(tools, call.name) orelse {
            try self.recordToolResult(turn_id, observer, call.id, "tool not found", true);
            return;
        };

        emitTool(observer, .{ .call = call });

        if (try validateArguments(allocator, tool, call.arguments)) |message| {
            defer allocator.free(message);
            try self.recordToolResult(turn_id, observer, call.id, message, true);
            return;
        }

        const result = tool.invoke(allocator, call, env) catch |err| {
            const output = try std.fmt.allocPrint(
                allocator,
                "tool failed: {s}",
                .{@errorName(err)},
            );
            defer allocator.free(output);
            try self.recordToolResult(turn_id, observer, call.id, output, true);
            return;
        };
        defer allocator.free(result.call_id);
        defer allocator.free(result.output);

        try self.recordToolResult(turn_id, observer, result.call_id, result.output, result.failed);
    }

    /// 把工具结果同时发给观察者并落盘。output 立刻被深拷贝，调用方无需保留。
    fn recordToolResult(
        self: *Agent,
        turn_id: u64,
        observer: Observer,
        call_id: []const u8,
        output: []const u8,
        failed: bool,
    ) std.mem.Allocator.Error!void {
        const result: Tool.Result = .{ .call_id = call_id, .output = output, .failed = failed };
        emitTool(observer, .{ .result = result });
        try self.append(turn_id, .{ .tool_result = result });
    }

    // ---- 完成分类、纠正与重试 ----

    const Outcome = enum { accepted, corrected, rejected, held };

    fn classify(self: *Agent, ctx: *TurnCtx, observer: Observer) (std.mem.Allocator.Error || error{InvalidCandidate})!Outcome {
        const response = ctx.response.?;
        const completion = firstCompletionCall(response.tool_calls);

        if (completion) |index| {
            if (response.tool_calls.len != 1) return self.rejectBatch(ctx, observer, reminder_batch_rejected);
            if (!try isCompleteArguments(ctx.allocator, response.tool_calls[index].arguments)) {
                return self.rejectBatch(ctx, observer, "complete_task arguments must be an empty JSON object or omitted. Call complete_task alone with no parameters.");
            }
            if (hasVisibleText(response.text)) {
                // 同响应报告优先：旧候选不再发送，但记录保留为 assistant
                // （真实输出，计入后续请求的 token），不会在实时流里形成两份报告。
                ctx.candidate = null;
                try self.commit(ctx, observer, true);
                ctx.terminal = .completed;
                return .accepted;
            }
            if (ctx.candidate != null) {
                // 报告在更早的响应里出现过：先落 complete_task 的调用与回执，
                // 再把候选定稿并移到记录末尾。客户端与历史回放都是先终止调用再汇报。
                try self.commit(ctx, observer, true);
                try self.promoteCandidate(ctx, observer);
                ctx.terminal = .completed;
                return .accepted;
            }
            // 既没有同响应报告，也没有早先的报告：拒绝并要求补交。
            return self.rejectBatch(ctx, observer, reminder_final_missing);
        }

        if (response.tool_calls.len == 0) {
            if (!hasVisibleText(response.text)) {
                try self.commit(ctx, observer, false);
                correct(ctx, reminder_final_missing);
                return .corrected;
            }
            // 纯文本不再终止：正文照常落盘（真实输出，计入后续请求），
            // 但在 complete_task 之前不发给客户端；旧候选先补发为普通文本。
            self.releaseCandidate(ctx, observer);
            try self.commit(ctx, observer, false);
            self.holdCandidate(ctx);
            correct(ctx, reminder_final_missing);
            return .held;
        }

        // 普通工具批次：候选作废，补发为普通文本后继续工作。
        self.releaseCandidate(ctx, observer);
        try self.commit(ctx, observer, false);
        ctx.corrections = 0;
        ctx.reminder = null;
        return .accepted;
    }

    /// 把刚提交的 assistant 正文记为候选，暂不发给客户端。
    fn holdCandidate(self: *Agent, ctx: *TurnCtx) void {
        const last = self.records.items[self.records.items.len - 1];
        ctx.candidate = .{ .seq = last.id };
    }

    /// 候选作废（模型继续工作）：按产生它的 attempt 补发为普通文本。
    fn releaseCandidate(self: *Agent, ctx: *TurnCtx, observer: Observer) void {
        const candidate = ctx.candidate orelse return;
        ctx.candidate = null;
        const text = self.candidateText(candidate) orelse return;
        if (observer.model) |sink| sink.emit(.{ .text = text });
    }

    /// 候选定稿：把该 assistant 记录改成 final 并移到记录末尾、重排序号，
    /// 保证落盘与历史回放顺序和实时流一致（`complete_task` 调用/回执之后才是汇报）。
    /// turn 记录在收尾时一次性落盘，不需要 SQL UPDATE。
    fn promoteCandidate(self: *Agent, ctx: *TurnCtx, observer: Observer) error{InvalidCandidate}!void {
        const candidate = ctx.candidate orelse return error.InvalidCandidate;
        ctx.candidate = null;
        const items = self.records.items;
        const at = blk: {
            for (items, 0..) |record, i| {
                if (record.id == candidate.seq) break :blk i;
            }
            return error.InvalidCandidate;
        };
        const text = switch (items[at].part) {
            .assistant => |value| value,
            else => return error.InvalidCandidate,
        };
        const len = items.len;
        const moved = items[at];
        var j = at;
        while (j + 1 < len) : (j += 1) {
            var record = items[j + 1];
            record.id -= 1;
            items[j] = record;
        }
        var final_record = moved;
        final_record.id = self.next_id - 1;
        final_record.part = .{ .final = text };
        items[len - 1] = final_record;
        var k = at;
        while (k < len) : (k += 1) {
            items[k].parent_id = if (k == 0) null else items[k - 1].id;
        }
        if (observer.model) |sink| sink.emit(.{ .final = text });
    }

    fn candidateText(self: *Agent, candidate: Candidate) ?[]const u8 {
        for (self.records.items) |record| {
            if (record.id != candidate.seq) continue;
            return switch (record.part) {
                .assistant, .final => |text| text,
                else => null,
            };
        }
        return null;
    }

    fn correct(ctx: *TurnCtx, reminder: []const u8) void {
        ctx.corrections += 1;
        ctx.reminder = reminder;
        if (ctx.corrections >= max_protocol_corrections) ctx.terminal = .final_missing;
    }

    /// 拒绝整批执行，但保留调用/失败回执配对，模型可据此纠正。
    fn rejectBatch(self: *Agent, ctx: *TurnCtx, observer: Observer, reminder: []const u8) std.mem.Allocator.Error!Outcome {
        for (ctx.response.?.tool_calls) |call| try self.append(ctx.turn_id, .{ .tool_call = call });
        for (ctx.response.?.tool_calls) |call| {
            emitTool(observer, .{ .call = call });
            try self.recordToolResult(ctx.turn_id, observer, call.id, reminder, true);
        }
        correct(ctx, reminder);
        return .rejected;
    }

    fn commit(self: *Agent, ctx: *TurnCtx, observer: Observer, final: bool) std.mem.Allocator.Error!void {
        const start = self.records.items.len;
        errdefer self.rollbackTo(start);
        const response = ctx.response.?;
        if (response.reasoning) |reasoning| {
            if (reasoning.len != 0) try self.append(ctx.turn_id, .{ .reasoning = reasoning });
        }
        if (final) {
            // 终止响应：先落 complete_task 调用与回执，再落最终报告，
            // 让落盘/历史回放顺序与实时事件一致；非可见正文不当 final。
            for (response.tool_calls) |call| {
                try self.append(ctx.turn_id, .{ .tool_call = call });
                if (std.mem.eql(u8, call.name, complete_task_name)) {
                    emitTool(observer, .{ .call = call });
                    try self.recordToolResult(ctx.turn_id, observer, call.id, "complete_task accepted: the final report was received and the turn is complete.", false);
                }
            }
            if (hasVisibleText(response.text)) {
                try self.append(ctx.turn_id, .{ .final = response.text });
            }
            return;
        }
        if (response.text.len != 0) {
            try self.append(ctx.turn_id, .{ .assistant = response.text });
        }
        for (response.tool_calls) |call| {
            try self.append(ctx.turn_id, .{ .tool_call = call });
        }
    }

    /// reset 广播：让边界层丢弃该尝试的临时 text/reasoning/final。
    /// 只清临时增量，已提交的工具工作（各自已有事件与记录）不受影响。
    fn emitReset(self: *Agent, observer: Observer, attempt: u32) void {
        _ = self;
        if (observer.model) |sink| sink.emit(.{ .response_reset = attempt });
    }

    /// 把本次尝试的 text 改写为 final，不改变原始模型适配器。
    const AttemptSink = struct {
        sink: ?Model.Sink,
        allocator: std.mem.Allocator,
        text_buf: std.ArrayList(u8) = .empty,
        reasoning_buf: std.ArrayList(u8) = .empty,

        fn onDelta(context: *anyopaque, delta: Model.Delta) void {
            const self: *AttemptSink = @ptrCast(@alignCast(context));
            switch (delta) {
                .text => |text| {
                    self.text_buf.appendSlice(self.allocator, text) catch {};
                },
                .reasoning => |text| {
                    self.reasoning_buf.appendSlice(self.allocator, text) catch {};
                },
                else => {},
            }
        }

        fn flush(self: *AttemptSink) void {
            const sink = self.sink orelse return;
            if (self.text_buf.items.len != 0) sink.emit(.{ .text = self.text_buf.items });
        }

        fn deinit(self: *AttemptSink, allocator: std.mem.Allocator) void {
            self.text_buf.deinit(allocator);
            self.reasoning_buf.deinit(allocator);
        }

        /// reasoning 在分类前交付：有流式缓冲就用缓冲，否则用完整响应兜底，
        /// 清掉缓冲避免后续 flush/finish 重复发送。
        fn flushReasoning(self: *AttemptSink, response: Model.Response) void {
            const text = if (self.reasoning_buf.items.len != 0)
                self.reasoning_buf.items
            else if (response.reasoning) |reasoning|
                reasoning
            else
                return;
            if (text.len == 0) return;
            if (self.sink) |sink| sink.emit(.{ .reasoning = text });
            self.reasoning_buf.clearRetainingCapacity();
        }

        fn finish(self: *AttemptSink, response: Model.Response) void {
            if (self.text_buf.items.len == 0 and response.text.len != 0) {
                const sink = self.sink orelse return;
                sink.emit(.{ .text = response.text });
            }
        }

        /// 终止响应只交付最终报告：complete_task 之后不再跟 reasoning/空文本。
        fn flushFinal(self: *AttemptSink, response: Model.Response) void {
            const sink = self.sink orelse return;
            if (hasVisibleText(self.text_buf.items)) {
                sink.emit(.{ .final = self.text_buf.items });
            } else if (hasVisibleText(response.text)) {
                sink.emit(.{ .final = response.text });
            }
        }
    };
    /// 跑一个 turn 并把新增记录落盘：执行与持久化都属于 Agent，
    /// Scheduler 只做准入和簿记，不感知 turn 内容。
    pub fn runTurn(
        self: *Agent,
        model: *const Model,
        tools: []const Tool,
        input: []const u8,
        observer: Observer,
        control: Control,
        env: Tool.Env,
    ) TurnError!Turn {
        if (self.state != .idle and !(self.state == .preparing and self.active_turn != null))
            return error.Busy;
        const storage = self.storage orelse return error.NotRegistered;

        // 本轮选择的模型可覆盖上下文窗口；压缩阈值按窗口占比计算。
        if (control.model_config) |cfg| {
            if (cfg.context_window) |window| self.context_options.window_tokens = window;
        }
        const history_start = self.records.items.len;
        const next_id_before = self.next_id;
        const next_turn_before = self.next_turn_id;

        const reason = self.run(model, tools, input, observer, control, env);

        // 压缩前取消等早退路径不产生记录，不要把空切片写成 turn。
        if (self.records.items.len > history_start) {
            storage.appendTurn(self.id, self.records.items[history_start..]) catch |err| {
                self.rollbackTo(history_start);
                // rollbackTo 只能按内存路径重算；恢复前必须把 restore 对齐的
                // session 全局 floor 放回去，否则 rewind 后一次失败会永久 HistoryConflict。
                self.next_id = next_id_before;
                self.next_turn_id = next_turn_before;
                self.failPersist(.{ .failed = @errorName(err) });
                return err;
            };
        }
        self.finishTurn(reason);
        return .{ .reason = reason, .added = self.records.items[history_start..] };
    }
};
/// 一个 turn 的结果：终态原因与本 turn 新增的记录（只读）。
pub const Turn = struct {
    reason: StopReason,
    added: []const Record,
};

pub const TurnError = Storage.Error || error{ Busy, NotRegistered };

// ---- 工具调度辅助 ----

fn emitTool(observer: Observer, event: ToolEvent) void {
    if (observer.tool) |tool| tool.onEvent(tool.context, event);
}

fn findTool(tools: []const Tool, name: []const u8) ?Tool {
    for (tools) |tool| if (std.mem.eql(u8, tool.name, name)) return tool;
    return null;
}

/// 应用工具保持原序；同名项由固定控制定义取代，恰好注入一次。
fn prepareTools(allocator: std.mem.Allocator, tools: []const Tool) std.mem.Allocator.Error![]const Tool {
    var count: usize = 1;
    for (tools) |tool| if (!std.mem.eql(u8, tool.name, complete_task_name)) {
        count += 1;
    };
    const list = try allocator.alloc(Tool, count);
    var i: usize = 0;
    for (tools) |tool| {
        if (std.mem.eql(u8, tool.name, complete_task_name)) continue;
        list[i] = tool;
        i += 1;
    }
    list[i] = .{ .name = complete_task_name, .description = complete_task_description, .risk = .read, .parameters = complete_task_parameters };
    return list;
}

/// 响应里的第一个 complete_task 调用下标。
fn firstCompletionCall(calls: []const Tool.Call) ?usize {
    for (calls, 0..) |call, i| {
        if (std.mem.eql(u8, call.name, complete_task_name)) return i;
    }
    return null;
}

/// 完成调用的参数校验：空或省略视为合法（无参数工具），否则必须是 JSON 对象。
fn isCompleteArguments(allocator: std.mem.Allocator, arguments: []const u8) std.mem.Allocator.Error!bool {
    if (std.mem.trim(u8, arguments, " \t\r\n").len == 0) return true;
    const parsed = std.json.parseFromSlice(std.json.Value, allocator, arguments, .{}) catch |err| switch (err) {
        error.OutOfMemory => return error.OutOfMemory,
        else => return false,
    };
    defer parsed.deinit();
    return parsed.value == .object and parsed.value.object.count() == 0;
}

/// 报告至少要有可读字符；只有标点或空白（例如占位符 "..."）不算有效最终报告。
fn hasVisibleText(text: []const u8) bool {
    for (text) |byte| {
        if (std.ascii.isAlphanumeric(byte) or byte >= 0x80) return true;
    }
    return false;
}

test "只有标点或空白的报告不算有效内容" {
    try std.testing.expect(!hasVisibleText("..."));
    try std.testing.expect(!hasVisibleText(" \n\t"));
    try std.testing.expect(hasVisibleText("ok"));
    try std.testing.expect(hasVisibleText("报告"));
}

/// 按工具的 schema 校验模型给出的 arguments。
/// 返回 null 表示合法，否则返回错误说明，调用方负责 free。
/// 只校验必需字段的缺失与类型。未知字段放行，有的模型会多给，交给工具实现处理。
fn validateArguments(
    allocator: std.mem.Allocator,
    tool: Tool,
    arguments: []const u8,
) std.mem.Allocator.Error!?[]u8 {
    // 解析结果只在本次校验里使用，挂在局部 arena 上。返回的错误文案才用调用方
    // 的 allocator，避免把整棵 JSON 树带进 agent 的长生命周期内存。
    var arena = std.heap.ArenaAllocator.init(allocator);
    defer arena.deinit();

    const parsed = std.json.parseFromSliceLeaky(
        std.json.Value,
        arena.allocator(),
        arguments,
        .{},
    ) catch return try invalidArguments(allocator, "not valid JSON");

    if (parsed != .object)
        return try invalidArguments(allocator, "must be a JSON object");

    for (tool.parameters.required) |name| {
        const value = parsed.object.get(name) orelse {
            const detail = try std.fmt.allocPrint(arena.allocator(), "missing \"{s}\"", .{name});
            return try invalidArguments(allocator, detail);
        };

        // required 里的字段没有对应的 properties 定义：工具 schema 自身写错了。
        // 存在性已经检查过，类型校验只能跳过，打个 stderr 让工具作者看见。
        const property: ?Tool.Parameters.Property = for (tool.parameters.properties) |p| {
            if (std.mem.eql(u8, p.name, name)) break p;
        } else null;
        const kind = (property orelse {
            std.debug.print(
                "tool {s}: required 字段 {s} 缺少 properties 定义，类型校验被跳过\n",
                .{ tool.name, name },
            );
            continue;
        }).kind;

        const matches = switch (kind) {
            .string => value == .string,
            .integer => value == .integer,
            .boolean => value == .bool,
        };
        if (!matches) {
            const detail = try std.fmt.allocPrint(
                arena.allocator(),
                "\"{s}\" must be {s}",
                .{ name, kind.jsonName() },
            );
            return try invalidArguments(allocator, detail);
        }
    }
    return null;
}

/// 拼出 validateArguments 的错误文案，统一前缀。
fn invalidArguments(allocator: std.mem.Allocator, detail: []const u8) std.mem.Allocator.Error![]u8 {
    return std.fmt.allocPrint(allocator, "invalid arguments: {s}", .{detail});
}

// ---- 记录辅助：序号续排、深拷贝、释放 ----

/// 序列号按已见最大值续排。加法溢出时落到 maxInt，历史重建不因单条溢出而崩。
fn nextSeq(current: u64, seen: u64) u64 {
    return @max(current, std.math.add(u64, seen, 1) catch std.math.maxInt(u64));
}

// ---- 测试 ----

fn testEnv() Tool.Env {
    return .{ .io = std.testing.io, .cwd = "." };
}

const FakeModel = struct {
    responses: []const Model.Response,
    index: usize = 0,

    fn request(
        context: *anyopaque,
        allocator: std.mem.Allocator,
        value: Model.Request,
    ) Model.CallError!Model.Response {
        _ = value;
        const self: *FakeModel = @ptrCast(@alignCast(context));
        if (self.index >= self.responses.len) return error.Failed;
        const response = self.responses[self.index];
        self.index += 1;
        // Agent 会按调用方所有权释放响应，所以替身也要返回堆上的深拷贝。
        return response.deepDupe(allocator) catch return error.OutOfMemory;
    }
};

/// 翻取消位的假工具：invoke 时把共享标志置位。
const Flip = struct {
    cancel: *std.atomic.Value(bool),

    fn invoke(
        context: *anyopaque,
        allocator: std.mem.Allocator,
        call: Tool.Call,
        env: Tool.Env,
    ) Tool.Error!Tool.Result {
        _ = env;
        const self: *Flip = @ptrCast(@alignCast(context));
        self.cancel.store(true, .release);
        return .{
            .call_id = allocator.dupe(u8, call.id) catch return error.OutOfMemory,
            .output = allocator.dupe(u8, "ok") catch return error.OutOfMemory,
            .failed = false,
        };
    }
};

/// 计数型假工具：记录是否被真正调用。
const InvokeCounter = struct {
    var called: bool = false;

    fn invoke(
        context: *anyopaque,
        allocator: std.mem.Allocator,
        call: Tool.Call,
        env: Tool.Env,
    ) Tool.Error!Tool.Result {
        _ = context;
        _ = env;
        called = true;
        return .{
            .call_id = allocator.dupe(u8, call.id) catch return error.OutOfMemory,
            .output = allocator.dupe(u8, "ok") catch return error.OutOfMemory,
            .failed = false,
        };
    }
};

/// 捕获调度层传入 cwd 的假工具。
const CwdCapture = struct {
    var seen: []const u8 = "";

    fn invoke(
        context: *anyopaque,
        allocator: std.mem.Allocator,
        call: Tool.Call,
        env: Tool.Env,
    ) Tool.Error!Tool.Result {
        _ = context;
        seen = env.cwd;
        return .{
            .call_id = allocator.dupe(u8, call.id) catch return error.OutOfMemory,
            .output = allocator.dupe(u8, "ok") catch return error.OutOfMemory,
            .failed = false,
        };
    }
};

test "run：记录 reasoning，空 assistant 不落盘" {
    var fake = FakeModel{ .responses = &.{
        .{ .text = "", .reasoning = "think" },
        .{ .text = "report", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} },
    } };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    const reason = agent.run(&model, &.{}, "hi", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(reason) == .completed);
    // input、reasoning、tool_call(完成)、tool_result(回执)、final、turn_end。
    try std.testing.expectEqual(@as(usize, 6), agent.records.items.len);
    try std.testing.expectEqualStrings("think", agent.records.items[1].part.reasoning);
    try std.testing.expect(std.meta.activeTag(agent.records.items[2].part) == .tool_call);
    try std.testing.expect(std.meta.activeTag(agent.records.items[3].part) == .tool_result);
    try std.testing.expectEqualStrings("report", agent.records.items[4].part.final);
    try std.testing.expect(std.meta.activeTag(agent.records.items[4].part) == .final);
}

test "run：模型失败也补 turn_end" {
    var fake = FakeModel{ .responses = &.{} };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    const reason = agent.run(&model, &.{}, "hi", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(reason) == .failed);
    try std.testing.expectEqual(@as(usize, 2), agent.records.items.len); // input, turn_end
    try std.testing.expect(std.meta.activeTag(agent.records.items[1].part) == .turn_end);
}

test "validateArguments：缺必需字段、类型不对、格式不对都返回说明" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const tool = Tool{
        .name = "read",
        .description = "",
        .risk = .read,
        .parameters = .{
            .properties = &.{
                .{ .name = "path", .kind = .string, .description = "file path" },
                .{ .name = "limit", .kind = .integer, .description = "max lines" },
            },
            .required = &.{"path"},
        },
    };

    try std.testing.expect(try validateArguments(a, tool, "{\"path\":\"a.txt\"}") == null);

    const missing = (try validateArguments(a, tool, "{}")).?;
    try std.testing.expectEqualStrings("invalid arguments: missing \"path\"", missing);

    const wrong = (try validateArguments(a, tool, "{\"path\":42}")).?;
    try std.testing.expectEqualStrings("invalid arguments: \"path\" must be string", wrong);

    const not_object = (try validateArguments(a, tool, "[1]")).?;
    try std.testing.expectEqualStrings("invalid arguments: must be a JSON object", not_object);

    const not_json = (try validateArguments(a, tool, "nope")).?;
    try std.testing.expectEqualStrings("invalid arguments: not valid JSON", not_json);
}

test "dispatch：参数不合法时回给模型一条 failed 结果，不执行工具" {
    const tool = Tool{
        .name = "read",
        .description = "",
        .risk = .read,
        .parameters = .{
            .required = &.{"path"},
            .properties = &.{.{ .name = "path", .kind = .string, .description = "" }},
        },
        .invoke_fn = InvokeCounter.invoke,
    };
    InvokeCounter.called = false;

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    try agent.append(1, .{ .tool_call = .{ .id = "c1", .name = "read", .arguments = "{}" } });
    try agent.dispatch(
        &.{tool},
        1,
        .{ .id = "c1", .name = "read", .arguments = "{}" },
        .{},
        testEnv(),
    );

    try std.testing.expect(!InvokeCounter.called);
    try std.testing.expectEqual(@as(usize, 2), agent.records.items.len);
    const result = agent.records.items[1].part.tool_result;
    try std.testing.expect(result.failed);
    try std.testing.expectEqualStrings("invalid arguments: missing \"path\"", result.output);
}

test "dispatch：工具拿得到调度层给的 cwd" {
    const tool = Tool{
        .name = "bash",
        .description = "",
        .risk = .write,
        .invoke_fn = CwdCapture.invoke,
    };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    try agent.dispatch(
        &.{tool},
        1,
        .{ .id = "c1", .name = "bash", .arguments = "{}" },
        .{},
        .{ .io = std.testing.io, .cwd = "/tmp/project" },
    );
    try std.testing.expectEqualStrings("/tmp/project", CwdCapture.seen);
}

/// 必败工具：invoke 总是返回错误，验证错误回执文案。
const Boomer = struct {
    fn invoke(
        context: *anyopaque,
        allocator: std.mem.Allocator,
        call: Tool.Call,
        env: Tool.Env,
    ) Tool.Error!Tool.Result {
        _ = context;
        _ = allocator;
        _ = call;
        _ = env;
        return error.Failed;
    }
};

/// 会合型只读工具：两个调用互相等对方进入，只有真正并行才能同时通过。
/// 用自旋 + 短暂 sleep，避免死锁；超时视为未并行。
const Rendezvous = struct {
    var entered: [2]std.atomic.Value(u32) = .{ .{ .raw = 0 }, .{ .raw = 0 } };
    var met: std.atomic.Value(bool) = .{ .raw = false };

    fn invoke(
        context: *anyopaque,
        allocator: std.mem.Allocator,
        call: Tool.Call,
        env: Tool.Env,
    ) Tool.Error!Tool.Result {
        _ = context;
        const slot: usize = if (std.mem.eql(u8, call.id, "c1")) 0 else 1;
        entered[slot].store(1, .release);
        // 等对方进入：最多 ~2 秒，期间偶尔让出 CPU。
        var spins: usize = 0;
        while (spins < 2000) : (spins += 1) {
            if (entered[1 - slot].load(.acquire) != 0) {
                met.store(true, .release);
                break;
            }
            env.io.sleep(.fromMilliseconds(1), .awake) catch {};
        }
        return .{
            .call_id = allocator.dupe(u8, call.id) catch return error.OutOfMemory,
            .output = std.fmt.allocPrint(allocator, "out-{s}", .{call.id}) catch return error.OutOfMemory,
            .failed = false,
        };
    }
};

test "tooling：连续只读调用并行执行，结果按调用顺序回收" {
    if (builtin.single_threaded) return error.SkipZigTest;
    Rendezvous.entered = .{ .{ .raw = 0 }, .{ .raw = 0 } };
    Rendezvous.met = .{ .raw = false };

    const tool = Tool{
        .name = "probe",
        .description = "",
        .risk = .read,
        .invoke_fn = Rendezvous.invoke,
    };
    const calls = [_]Tool.Call{
        .{ .id = "c1", .name = "probe", .arguments = "{\"path\":\"a\"}" },
        .{ .id = "c2", .name = "probe", .arguments = "{\"path\":\"b\"}" },
    };
    var fake = FakeModel{ .responses = &.{
        .{ .text = "", .tool_calls = &calls },
        .{ .text = "done", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} },
    } };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    const reason = agent.run(&model, &.{tool}, "hi", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(reason) == .completed);

    // 只有并行执行，两个会合才同时通过。
    try std.testing.expect(Rendezvous.met.load(.acquire));

    // input, tool_call×2, tool_result×2, tool_call(完成), tool_result, final, turn_end。
    try std.testing.expectEqual(@as(usize, 9), agent.records.items.len);
    // 调用顺序落盘：c1 在 c2 前。
    try std.testing.expectEqualStrings("c1", agent.records.items[1].part.tool_call.id);
    try std.testing.expectEqualStrings("c2", agent.records.items[2].part.tool_call.id);
    // 结果按调用顺序回收：第一条结果是 c1 的。
    try std.testing.expectEqualStrings("c1", agent.records.items[3].part.tool_result.call_id);
    try std.testing.expectEqualStrings("out-c1", agent.records.items[3].part.tool_result.output);
    try std.testing.expectEqualStrings("c2", agent.records.items[4].part.tool_result.call_id);
    try std.testing.expectEqualStrings("out-c2", agent.records.items[4].part.tool_result.output);
}

/// 写型工具：记录进入顺序，证明写调用不进并行组。
/// call.id 指向响应内存，turn 结束就被释放，必须拷进静态缓冲。
const Sequence = struct {
    var order: [8][8]u8 = undefined;
    var lens: [8]usize = @splat(0);
    var count: usize = 0;

    fn reset() void {
        count = 0;
    }

    fn record(id: []const u8) void {
        if (count >= order.len) return;
        const n = @min(id.len, order[count].len);
        @memcpy(order[count][0..n], id[0..n]);
        lens[count] = n;
        count += 1;
    }

    fn got(i: usize) []const u8 {
        return order[i][0..lens[i]];
    }
};

const SeqTool = struct {
    kind: enum { read, write },

    fn invoke(
        context: *anyopaque,
        allocator: std.mem.Allocator,
        call: Tool.Call,
        env: Tool.Env,
    ) Tool.Error!Tool.Result {
        const self: *SeqTool = @ptrCast(@alignCast(context));
        switch (self.kind) {
            .read => {
                // 读慢一点，若写与读并行，写会插到读前完成。
                env.io.sleep(.fromMilliseconds(5), .awake) catch {};
                Sequence.record(call.id);
            },
            .write => Sequence.record(call.id),
        }
        return .{
            .call_id = allocator.dupe(u8, call.id) catch return error.OutOfMemory,
            .output = allocator.dupe(u8, "ok") catch return error.OutOfMemory,
            .failed = false,
        };
    }
};

test "tooling：写调用与读不并行，整体按调用顺序执行" {
    Sequence.reset();
    var read_tool = SeqTool{ .kind = .read };
    var write_tool = SeqTool{ .kind = .write };
    const tools = [_]Tool{
        .{ .name = "read", .description = "", .risk = .read, .context = &read_tool, .invoke_fn = SeqTool.invoke },
        .{ .name = "write", .description = "", .risk = .write, .context = &write_tool, .invoke_fn = SeqTool.invoke },
    };
    const calls = [_]Tool.Call{
        .{ .id = "r1", .name = "read", .arguments = "{\"path\":\"a\"}" },
        .{ .id = "w1", .name = "write", .arguments = "{}" },
        .{ .id = "r2", .name = "read", .arguments = "{\"path\":\"b\"}" },
    };
    var fake = FakeModel{ .responses = &.{
        .{ .text = "", .tool_calls = &calls },
        .{ .text = "done", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} },
    } };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    const reason = agent.run(&model, &tools, "hi", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(reason) == .completed);

    // 执行顺序 = 调用顺序：r1 先于 w1，w1 先于 r2（读的 5ms 睡眠若与写并行，
    // w1 会先落序）。
    try std.testing.expectEqual(@as(usize, 3), Sequence.count);
    try std.testing.expectEqualStrings("r1", Sequence.got(0));
    try std.testing.expectEqualStrings("w1", Sequence.got(1));
    try std.testing.expectEqualStrings("r2", Sequence.got(2));

    // 回执仍按调用顺序成对。
    // input, tool_call×3, tool_result×3, tool_call(完成), tool_result, final, turn_end。
    try std.testing.expectEqual(@as(usize, 11), agent.records.items.len);
    try std.testing.expectEqualStrings("r1", agent.records.items[4].part.tool_result.call_id);
    try std.testing.expectEqualStrings("w1", agent.records.items[5].part.tool_result.call_id);
    try std.testing.expectEqualStrings("r2", agent.records.items[6].part.tool_result.call_id);
}

test "tooling：混合批次里非法参数与工具失败按调用顺序回执" {
    Sequence.reset();
    var read_tool = SeqTool{ .kind = .read };
    const tools = [_]Tool{
        .{
            .name = "read",
            .description = "",
            .risk = .read,
            .context = &read_tool,
            .invoke_fn = SeqTool.invoke,
            .parameters = .{
                .required = &.{"path"},
                .properties = &.{.{ .name = "path", .kind = .string, .description = "" }},
            },
        },
        .{ .name = "boom", .description = "", .risk = .read, .invoke_fn = Boomer.invoke },
    };
    const calls = [_]Tool.Call{
        .{ .id = "bad", .name = "read", .arguments = "{}" },
        .{ .id = "err", .name = "boom", .arguments = "{}" },
        .{ .id = "good", .name = "read", .arguments = "{\"path\":\"a\"}" },
    };
    var fake = FakeModel{ .responses = &.{
        .{ .text = "", .tool_calls = &calls },
        .{ .text = "done", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} },
    } };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    const reason = agent.run(&model, &tools, "hi", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(reason) == .completed);

    // input, tool_call×3, tool_result×3, tool_call(完成), tool_result, final, turn_end。
    try std.testing.expectEqual(@as(usize, 12), agent.records.items.len);
    // 每个调用都有一条结果，顺序与调用一致。
    try std.testing.expectEqualStrings("bad", agent.records.items[4].part.tool_result.call_id);
    try std.testing.expect(agent.records.items[4].part.tool_result.failed);
    try std.testing.expectEqualStrings("invalid arguments: missing \"path\"", agent.records.items[4].part.tool_result.output);
    try std.testing.expectEqualStrings("err", agent.records.items[5].part.tool_result.call_id);
    try std.testing.expect(agent.records.items[5].part.tool_result.failed);
    try std.testing.expectEqualStrings("tool failed: Failed", agent.records.items[5].part.tool_result.output);
    try std.testing.expectEqualStrings("good", agent.records.items[6].part.tool_result.call_id);
    try std.testing.expect(!agent.records.items[6].part.tool_result.failed);
    // 非法参数的工具不得执行：只有 good 进了执行序。
    try std.testing.expectEqual(@as(usize, 1), Sequence.count);
    try std.testing.expectEqualStrings("good", Sequence.got(0));
}

test "run：超阈值先写压缩检查点，再发本轮请求" {
    // 3 个历史 turn，每轮约 500 token，窗口 1200 → 占比 >80%，触发 S3。
    var turn_buffer: [1_000]u8 = undefined;
    @memset(turn_buffer[0..], 'x');
    var agent = Agent{
        .id = 1,
        .allocator = std.testing.allocator,
        .context_options = .{ .window_tokens = 1_200 },
    };
    defer agent.deinit();

    var turn: u64 = 1;
    while (turn <= 3) : (turn += 1) {
        try agent.append(turn, .{ .input = &turn_buffer });
        try agent.append(turn, .{ .assistant = &turn_buffer });
        try agent.append(turn, .{ .turn_end = .completed });
    }

    // 第 1 次请求是摘要调用，第 2 次是本轮主请求。
    var fake = FakeModel{ .responses = &.{
        .{ .text = "compacted summary" },
        .{ .text = "done", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} },
    } };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    const reason = agent.run(&model, &.{}, "继续", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(reason) == .completed);

    // 检查点应位于本轮 input 之前，until 是第一轮最后一条记录。
    var summary_index: ?usize = null;
    for (agent.records.items, 0..) |record, i| {
        if (record.part == .summary) {
            summary_index = i;
            break;
        }
    }
    try std.testing.expect(summary_index != null);
    const summary = agent.records.items[summary_index.?].part.summary;
    try std.testing.expectEqual(@as(u64, 3), summary.until);
    try std.testing.expectEqualStrings("compacted summary", summary.text);
    // 检查点必须在本轮 input 之前（最后一条 input 即本轮）。
    var input_index: usize = 0;
    for (agent.records.items, 0..) |record, i| {
        if (record.part == .input) input_index = i;
    }
    try std.testing.expect(summary_index.? < input_index);
}

test "Agent 状态机：tool_call 往返后 completed，Turn 只保留载体" {
    const calls = [_]Tool.Call{.{ .id = "c1", .name = "echo", .arguments = "{}" }};
    var fake = FakeModel{ .responses = &.{
        .{ .text = "calling", .tool_calls = &calls },
        .{ .text = "done", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} },
    } };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    try std.testing.expectEqual(AgentState.idle, agent.state);

    const turn_id = try agent.beginTurn();
    try std.testing.expectError(error.Busy, agent.beginTurn());
    try std.testing.expectEqual(AgentState.preparing, agent.state);
    try std.testing.expectEqual(turn_id, agent.active_turn.?.id);

    const reason = agent.run(&model, &.{}, "hi", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(reason) == .completed);
    // 返回时停在 persisting，idle 由 finishTurn 收尾，Scheduler 也这么做。
    agent.finishTurn(.completed);
    try std.testing.expectEqual(AgentState.idle, agent.state);
    try std.testing.expect(agent.active_turn == null);
    try std.testing.expect(agent.last_outcome != null);
    try std.testing.expect(std.meta.activeTag(agent.last_outcome.?) == .completed);

    // 普通工具往返后，complete_task 与正文同响应直接收尾 completed。
    // input、assistant、tool_call、tool_result、tool_call(完成)、tool_result(回执)、final、turn_end。
    try std.testing.expectEqual(@as(usize, 8), agent.records.items.len);
    try std.testing.expect(std.meta.activeTag(agent.records.items[0].part) == .input);
    try std.testing.expect(std.meta.activeTag(agent.records.items[1].part) == .assistant);
    try std.testing.expect(std.meta.activeTag(agent.records.items[2].part) == .tool_call);
    try std.testing.expect(std.meta.activeTag(agent.records.items[3].part) == .tool_result);
    try std.testing.expect(std.meta.activeTag(agent.records.items[4].part) == .tool_call);
    try std.testing.expect(std.meta.activeTag(agent.records.items[5].part) == .tool_result);
    try std.testing.expectEqualStrings("done", agent.records.items[6].part.final);
    try std.testing.expect(std.meta.activeTag(agent.records.items[6].part) == .final);
    try std.testing.expect(std.meta.activeTag(agent.records.items[7].part) == .turn_end);
}

test "Agent 状态机：取消与归档路径" {
    var cancel_flag: std.atomic.Value(bool) = .{ .raw = false };
    var flipper = Flip{ .cancel = &cancel_flag };
    const tool = Tool{
        .name = "bash",
        .description = "",
        .risk = .write,
        .context = &flipper,
        .invoke_fn = Flip.invoke,
    };

    const calls = [_]Tool.Call{.{ .id = "c1", .name = "bash", .arguments = "{}" }};
    var fake = FakeModel{ .responses = &.{.{ .text = "calling", .tool_calls = &calls }} };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    // 工具执行时翻取消位：本轮 tooling 走完，下一轮 modeling 看到
    // cancel_requested → cancelling → persisting，并有 turn_end 落盘。
    const reason = agent.run(
        &model,
        &.{tool},
        "hi",
        .{},
        .{ .cancel = &cancel_flag },
        testEnv(),
    );
    try std.testing.expect(std.meta.activeTag(reason) == .cancelled);
    // input, assistant, tool_call, tool_result, turn_end
    try std.testing.expectEqual(@as(usize, 5), agent.records.items.len);
    agent.finishTurn(.cancelled);
    try std.testing.expectEqual(AgentState.idle, agent.state);
    try std.testing.expect(agent.active_turn == null);

    // archived 下开不了 turn。
    agent.setArchived(true);
    try std.testing.expectEqual(AgentState.archived, agent.state);
    const blocked = agent.run(&model, &.{}, "while archived", .{}, .{}, testEnv());
    try std.testing.expect(std.meta.activeTag(blocked) == .failed);
    try std.testing.expectEqual(AgentState.archived, agent.state);
    agent.setArchived(false);
    try std.testing.expectEqual(AgentState.idle, agent.state);
}

test "run：压缩前取消不产生空 turn" {
    var cancel_flag: std.atomic.Value(bool) = .{ .raw = true };
    var fake = FakeModel{ .responses = &.{} };
    const model = Model{ .context = &fake, .request_fn = FakeModel.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    const reason = agent.run(
        &model,
        &.{},
        "cancelled before input",
        .{},
        .{ .cancel = &cancel_flag },
        testEnv(),
    );
    try std.testing.expect(std.meta.activeTag(reason) == .cancelled);
    try std.testing.expectEqual(@as(usize, 0), agent.records.items.len);
    // 取消发生在写入任何记录前：状态机走 preparing→cancelling→persisting，
    // has_input 守卫挡掉空 turn_end，run 返回时停在 persisting，由 finishTurn 收尾。
    agent.finishTurn(.cancelled);
    try std.testing.expectEqual(AgentState.idle, agent.state);
    try std.testing.expect(agent.active_turn == null);
}

const CompletionScript = struct {
    const Step = union(enum) { response: Model.Response, failure: Model.CallError };
    steps: []const Step,
    index: usize = 0,
    reminders: usize = 0,
    resets: usize = 0,
    finals: usize = 0,
    texts: usize = 0,
    reasonings: usize = 0,
    closed_requests: usize = 0,
    last_text: []const u8 = "",

    fn request(context: *anyopaque, allocator: std.mem.Allocator, value: Model.Request) Model.CallError!Model.Response {
        const self: *CompletionScript = @ptrCast(@alignCast(context));
        if (value.reminder != null) self.reminders += 1;
        if (value.tools.len == 0) self.closed_requests += 1;
        if (self.index >= self.steps.len) return error.Failed;
        const step = self.steps[self.index];
        self.index += 1;
        switch (step) {
            .response => |response| return response.deepDupe(allocator),
            .failure => |failure| {
                if (value.sink) |sink| sink.emit(.{ .text = "discarded partial" });
                return failure;
            },
        }
    }

    fn observe(context: *anyopaque, delta: Model.Delta) void {
        const self: *CompletionScript = @ptrCast(@alignCast(context));
        switch (delta) {
            .response_reset => self.resets += 1,
            .final => self.finals += 1,
            .text => |text| {
                self.texts += 1;
                self.last_text = text;
            },
            .reasoning => self.reasonings += 1,
            else => {},
        }
    }
};

test "完成协议：普通文本先扣住，complete_task 定稿" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "final answer" } },
        .{ .response = .{ .text = "", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    // 文本当时没发出；complete_task 到达时才以 final 发出一次。
    try std.testing.expectEqual(@as(usize, 1), script.finals);
    try std.testing.expectEqual(@as(usize, 0), script.texts);
    var final_text: ?[]const u8 = null;
    for (agent.records.items) |record| switch (record.part) {
        .assistant => return error.HeldTextWasCommittedAsAssistant,
        .final => |text| final_text = text,
        else => {},
    };
    // 定稿是就地改 kind：记录里只有一份报告。
    try std.testing.expectEqualStrings("final answer", final_text.?);
    try std.testing.expect(agent.records.items[agent.records.items.len - 1].part.turn_end == .completed);
}

test "完成协议：无报告的 complete_task 被拒绝并补提示" {
    const emptyComplete = Model.Response{ .text = "", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} };
    var script = CompletionScript{ .steps = &.{
        .{ .response = emptyComplete },
        .{ .response = .{ .text = "the report", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    // 第一次被拒绝并发提醒；工具表始终不关闭。
    try std.testing.expectEqual(@as(usize, 1), script.reminders);
    try std.testing.expectEqual(@as(usize, 0), script.closed_requests);
    try std.testing.expectEqual(@as(usize, 1), script.finals);
    var failed_receipts: usize = 0;
    for (agent.records.items) |record| switch (record.part) {
        .tool_result => |result| if (result.failed) {
            failed_receipts += 1;
        },
        else => {},
    };
    try std.testing.expectEqual(@as(usize, 1), failed_receipts);
}

test "完成协议：连续无报告的 complete_task 最终 final_missing" {
    const emptyComplete = Model.Response{ .text = "", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} };
    var script = CompletionScript{ .steps = &.{
        .{ .response = emptyComplete },
        .{ .response = emptyComplete },
        .{ .response = emptyComplete },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .final_missing);
    try std.testing.expectEqual(@as(usize, 0), script.finals);
    try std.testing.expect(agent.records.items[agent.records.items.len - 1].part.turn_end == .final_missing);
}

test "完成协议：混批被拒绝且无副作用" {
    const complete = Model.Response{ .text = "verified report", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} };
    const ordinary = Tool.Call{ .id = "ordinary", .name = "write", .arguments = "{}" };
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "rejected", .tool_calls = &.{ ordinary, complete.tool_calls[0] } } },
        .{ .response = complete },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    InvokeCounter.called = false;
    const reason = agent.run(&model, &.{.{ .name = "write", .description = "", .risk = .write, .invoke_fn = InvokeCounter.invoke }}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    try std.testing.expect(!InvokeCounter.called);
    try std.testing.expectEqual(@as(usize, 1), script.resets);
    try std.testing.expectEqual(@as(usize, 1), script.finals);
    // 没有 final 阶段，工具表从不关闭。
    try std.testing.expectEqual(@as(usize, 0), script.closed_requests);
}

test "模型瞬断：丢弃失败增量，从已提交历史重试并保留最终阶段" {
    const failures = [_]Model.CallError{ error.IncompleteStream, error.ReadFailed, error.ResponseReset, error.Timeout, error.Truncated, error.UpstreamUnavailable };
    for (failures) |failure| {
        var script = CompletionScript{ .steps = &.{
            .{ .failure = failure },
            .{ .response = .{ .text = "clean report", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
        } };
        const model = Model{ .context = &script, .request_fn = CompletionScript.request };
        var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
        defer agent.deinit();
        const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
        try std.testing.expect(reason == .completed);
        try std.testing.expectEqual(@as(usize, 1), script.resets);
        try std.testing.expectEqual(@as(usize, 1), script.finals);
        try std.testing.expectEqual(@as(usize, 0), script.closed_requests);
        try std.testing.expectEqualStrings("clean report", agent.records.items[agent.records.items.len - 2].part.final);
        for (agent.records.items) |record| try std.testing.expect(record.part != .assistant);
    }
}

test "模型失败：瞬断重试耗尽，永久失败与取消不重试" {
    const cases = [_]struct { failure: Model.CallError, count: usize }{
        .{ .failure = error.IncompleteStream, .count = max_transient_retries },
        .{ .failure = error.AuthenticationFailed, .count = 1 },
        .{ .failure = error.Failed, .count = 1 },
        .{ .failure = error.OutOfMemory, .count = 1 },
        .{ .failure = error.Cancelled, .count = 1 },
    };
    for (cases) |case| {
        var script = CompletionScript{ .steps = &.{ .{ .failure = case.failure }, .{ .failure = case.failure }, .{ .failure = case.failure } } };
        const model = Model{ .context = &script, .request_fn = CompletionScript.request };
        var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
        defer agent.deinit();
        const reason = agent.run(&model, &.{}, "finish", .{}, .{}, testEnv());
        try std.testing.expectEqual(case.count, script.index);
        if (case.failure == error.Cancelled) {
            try std.testing.expect(reason == .cancelled);
        } else {
            try std.testing.expectEqualStrings(@errorName(case.failure), reason.failed);
        }
    }
}

test "完成协议：候选被普通工具批次作废后补发为文本" {
    const ordinary = Tool.Call{ .id = "ordinary", .name = "write", .arguments = "{}" };
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "draft report" } },
        .{ .response = .{ .text = "working", .tool_calls = &.{ordinary} } },
        .{ .response = .{ .text = "final report", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    InvokeCounter.called = false;
    const reason = agent.run(&model, &.{.{ .name = "write", .description = "", .risk = .write, .invoke_fn = InvokeCounter.invoke }}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    try std.testing.expect(InvokeCounter.called);
    // draft 在工具批次到来时补发，working 也按普通文本发出；只有最终报告是 final。
    try std.testing.expectEqual(@as(usize, 2), script.texts);
    try std.testing.expectEqual(@as(usize, 1), script.finals);
}

test "完成协议：连续纯文本只保留最后一个候选" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "first" } },
        .{ .response = .{ .text = "second" } },
        .{ .response = .{ .text = "", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    // first 被下一个候选顶掉时补发为文本，second 定稿为 final。
    try std.testing.expectEqual(@as(usize, 1), script.texts);
    try std.testing.expectEqual(@as(usize, 1), script.finals);
    var final_text: ?[]const u8 = null;
    for (agent.records.items) |record| switch (record.part) {
        .final => |text| final_text = text,
        else => {},
    };
    try std.testing.expectEqualStrings("second", final_text.?);
}

test "完成协议：同响应报告优先，旧候选不再发送" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "old candidate" } },
        .{ .response = .{ .text = "new report", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    // 旧候选被丢弃，既不作为 text 也不作为 final 发出。
    try std.testing.expectEqual(@as(usize, 0), script.texts);
    try std.testing.expectEqual(@as(usize, 1), script.finals);
    var final_text: ?[]const u8 = null;
    for (agent.records.items) |record| switch (record.part) {
        .final => |text| final_text = text,
        else => {},
    };
    try std.testing.expectEqualStrings("new report", final_text.?);
}

test "完成协议：complete_task 参数非空被拒绝" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{\"report\":\"x\"}" }} } },
        .{ .response = .{ .text = "ok", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    try std.testing.expectEqual(@as(usize, 1), script.reminders);
    try std.testing.expectEqual(@as(usize, 1), script.finals);
}

test "完成协议：连续纯文本也会耗尽纠正次数" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "one" } },
        .{ .response = .{ .text = "two" } },
        .{ .response = .{ .text = "three" } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    // 三次"想结束却没走终止协议"，与缺报告同等计数。
    try std.testing.expect(reason == .final_missing);
    try std.testing.expectEqual(@as(usize, 3), script.texts);
    try std.testing.expectEqual(@as(usize, 0), script.finals);
}

test "完成协议：候选定稿忽略 complete_task 响应的非可见正文" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "draft report" } },
        .{ .response = .{ .text = "\n", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    // 空白响应正文不产生第二条 final，也不触发第二次 final 事件。
    try std.testing.expectEqual(@as(usize, 1), script.finals);
    try std.testing.expectEqual(@as(usize, 0), script.texts);
    try std.testing.expectEqual(@as(usize, 5), agent.records.items.len);
    try std.testing.expectEqualStrings("draft report", agent.records.items[3].part.final);
    try std.testing.expect(std.meta.activeTag(agent.records.items[1].part) == .tool_call);
    try std.testing.expect(std.meta.activeTag(agent.records.items[2].part) == .tool_result);
    for (agent.records.items, 0..) |record, i| {
        try std.testing.expectEqual(@as(u64, @intCast(i + 1)), record.id);
        if (i == 0) {
            try std.testing.expect(record.parent_id == null);
        } else {
            try std.testing.expectEqual(@as(?u64, @intCast(i)), record.parent_id);
        }
    }
}

test "完成协议：候选定稿移到末尾并保持序号链连续" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "draft", .reasoning = "r1" } },
        .{ .response = .{ .text = "", .reasoning = "r2" } },
        .{ .response = .{ .text = "\n", .reasoning = "r3", .tool_calls = &.{.{ .id = "complete", .name = complete_task_name, .arguments = "{}" }} } },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .completed);
    try std.testing.expectEqual(@as(usize, 1), script.finals);
    try std.testing.expectEqual(@as(usize, 0), script.texts);
    // reasoning 在分类前就实时交付（held、纠正、终止响应都不丢）。
    try std.testing.expectEqual(@as(usize, 3), script.reasonings);
    // input、r1、r2、r3、tool_call、tool_result、final、turn_end。
    try std.testing.expectEqual(@as(usize, 8), agent.records.items.len);
    const expected_kinds = [_][]const u8{ "input", "reasoning", "reasoning", "reasoning", "tool_call", "tool_result", "final", "turn_end" };
    for (agent.records.items, 0..) |record, i| {
        try std.testing.expectEqualStrings(expected_kinds[i], @tagName(std.meta.activeTag(record.part)));
        try std.testing.expectEqual(@as(u64, @intCast(i + 1)), record.id);
        if (i == 0) {
            try std.testing.expect(record.parent_id == null);
        } else {
            try std.testing.expectEqual(@as(?u64, @intCast(i)), record.parent_id);
        }
    }
    try std.testing.expectEqualStrings("draft", agent.records.items[6].part.final);
}

test "完成协议：候选在终局失败时补发为文本" {
    var script = CompletionScript{ .steps = &.{
        .{ .response = .{ .text = "draft report" } },
        .{ .failure = error.Failed },
    } };
    const model = Model{ .context = &script, .request_fn = CompletionScript.request };
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    const reason = agent.run(&model, &.{}, "finish", .{ .model = .{ .context = &script, .onDelta = CompletionScript.observe } }, .{}, testEnv());
    try std.testing.expect(reason == .failed);
    // 失败尝试的部分增量被丢弃（仍在 proxy 缓冲里），只释放候选正文。
    try std.testing.expectEqual(@as(usize, 1), script.texts);
    try std.testing.expectEqualStrings("draft report", script.last_text);
    try std.testing.expectEqual(@as(usize, 0), script.finals);
    try std.testing.expectEqual(@as(usize, 3), agent.records.items.len);
    try std.testing.expectEqualStrings("draft report", agent.records.items[1].part.assistant);
    try std.testing.expect(std.meta.activeTag(agent.records.items[2].part) == .turn_end);
}
