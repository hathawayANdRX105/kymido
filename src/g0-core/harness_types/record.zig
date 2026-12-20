//! 会话记录、状态机与观察者共享类型。
const std = @import("std");
const Tool = @import("tool_contract.zig").Tool;
const Model = @import("model_contract.zig").Model;
const RequestConfig = @import("model_contract.zig").RequestConfig;

/// turn 的结局原因，落盘成 last_stop，驱动外部状态展示。
pub const StopReason = union(enum) {
    completed,
    cancelled,
    /// 历史库兼容：不再产生，只用于读取旧 turn。
    max_iters,
    /// 完成握手/最终报告的纠正耗尽：没有可确认的最终报告，turn 不再推进。
    /// 不是成功。
    final_missing,
    failed: []const u8,
};

/// Agent 的会话状态。Turn 只是 `active_turn` 的执行载体，不拥有状态。
pub const AgentState = enum {
    idle,
    preparing,
    modeling,
    tooling,
    cancelling,
    persisting,
    archived,
};

/// Agent 状态机的转移事件。
pub const AgentEvent = union(enum) {
    prompt_received,
    prepared,
    model_response: struct { has_tool_calls: bool },
    /// 上游瞬断/协议纠正后的有界重试：状态不变，重新进入 modeling。
    retry,
    tool_result,
    cancel_requested,
    turn_stopped,
    persist_done,
    persist_failed,
    archive_requested,
    unarchive_requested,
};

/// 当前 turn 的执行载体。它不保存状态，状态在 Agent 上。
pub const ActiveTurn = struct {
    /// turn 序号，与 Record.turn_id 同源。
    id: u64,
    /// 取消位。外层置位，Agent 在安全点检查。
    cancel: std.atomic.Value(bool) = .{ .raw = false },
    /// 由外层设置，当前取 0 表示未记录时间。
    started_at: i64 = 0,
};

/// 会话元数据的运行时缓存，持久化仍由 Storage 负责。
pub const SessionMeta = struct {
    title: ?[]const u8 = null,
    archived: bool = false,
    workspace_id: ?u64 = null,
    last_active_at: ?i64 = null,
};

/// 给观察层读的状态快照。
pub const Snapshot = struct {
    state: AgentState,
    last_outcome: ?StopReason,
    archived: bool,
};

/// 压缩检查点：`id ≤ until` 的记录已由 `text` 摘要取代，发送视图跳过，
/// 落盘记录全量保留。
pub const Summary = struct {
    until: u64,
    text: []const u8,
};

/// 记录的种类与载荷。
pub const Part = union(enum) {
    input: []const u8,
    /// 模型返回的思维链，reasoning_content / reasoning，只展示与落盘。
    reasoning: []const u8,
    assistant: []const u8,
    /// 完成握手后的最终报告：一个 turn 有且只有一条，
    /// 只有它能把 turn 收尾为 completed。
    final: []const u8,
    tool_call: Tool.Call,
    tool_result: Tool.Result,
    /// 压缩检查点，见 `Summary`。
    summary: Summary,
    turn_end: StopReason,
};

pub const Record = struct {
    id: u64,
    parent_id: ?u64,
    turn_id: u64,
    part: Part,
    /// 实际创建时间（毫秒）；0 表示旧记录或非运行时记录，由存储层回填当前时间。
    created_at: i64 = 0,
};

pub fn deinitPart(allocator: std.mem.Allocator, part: Part) void {
    switch (part) {
        .input, .reasoning, .assistant, .final => |text| allocator.free(text),
        .tool_call => |call| {
            allocator.free(call.id);
            allocator.free(call.name);
            allocator.free(call.arguments);
        },
        .tool_result => |result| {
            allocator.free(result.call_id);
            allocator.free(result.output);
        },
        .summary => |summary| allocator.free(summary.text),
        .turn_end => |reason| switch (reason) {
            .failed => |text| allocator.free(text),
            else => {},
        },
    }
}

pub fn deepDupePart(allocator: std.mem.Allocator, part: Part) std.mem.Allocator.Error!Part {
    return switch (part) {
        .input => |text| .{ .input = try allocator.dupe(u8, text) },
        .reasoning => |text| .{ .reasoning = try allocator.dupe(u8, text) },
        .assistant => |text| .{ .assistant = try allocator.dupe(u8, text) },
        .final => |text| .{ .final = try allocator.dupe(u8, text) },
        .tool_call => |call| .{ .tool_call = .{
            .id = try allocator.dupe(u8, call.id),
            .name = try allocator.dupe(u8, call.name),
            .arguments = try allocator.dupe(u8, call.arguments),
        } },
        .tool_result => |result| .{ .tool_result = .{
            .call_id = try allocator.dupe(u8, result.call_id),
            .output = try allocator.dupe(u8, result.output),
            .failed = result.failed,
        } },
        .summary => |summary| .{ .summary = .{
            .until = summary.until,
            .text = try allocator.dupe(u8, summary.text),
        } },
        .turn_end => |reason| .{ .turn_end = switch (reason) {
            .failed => |text| .{ .failed = try allocator.dupe(u8, text) },
            else => reason,
        } },
    };
}

/// dispatch 产生的工具事件，给上层做展示/审批。
/// `result` 里的切片只在回调期间有效，要保留必须自己 copy。
pub const ToolEvent = union(enum) {
    call: Tool.Call,
    result: Tool.Result,
};

pub const ToolObserver = struct {
    context: *anyopaque,
    onEvent: *const fn (context: *anyopaque, event: ToolEvent) void,
};

/// 一个 turn 期间的上行观察者：模型增量与工具事件。
/// 两者都是观察，不参与控制流，传空结构就是完全不观察。
pub const Observer = struct {
    model: ?Model.Sink = null,
    tool: ?ToolObserver = null,
};

/// turn 级控制：取消标志由外层 ACP worker 持有，Agent 只在安全点检查。
pub const Control = struct {
    cancel: ?*const std.atomic.Value(bool) = null,
    /// 本轮模型覆盖；null 表示使用进程默认配置。
    model_config: ?RequestConfig = null,

    pub fn cancelled(self: Control) bool {
        const flag = self.cancel orelse return false;
        return flag.load(.acquire);
    }
};
