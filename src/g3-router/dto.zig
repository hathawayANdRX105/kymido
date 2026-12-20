//! Harness HTTP 的线上视图与事件形状。
const std = @import("std");

pub const HarnessStatusView = struct {
    enabled: bool,
    connected: bool,
    session_id: ?[]const u8 = null,
};

pub const HarnessSessionView = struct {
    session_id: []const u8,
    cwd: []const u8,
};

pub const HarnessSessionCreateRequest = struct {
    cwd: ?[]const u8 = null,
    title: ?[]const u8 = null,
};

pub const HarnessPromptRequest = struct {
    session_id: []const u8,
    text: []const u8,
    /// 会话的工作目录；省略时用 harness 配置的默认目录。
    cwd: ?[]const u8 = null,
    /// 前端仍带着旧的渠道字段；请求路由只认 model 与 thinking。
    channel_key: ?[]const u8 = null,
    model: ?[]const u8 = null,
    thinking: ?[]const u8 = null,
    /// 模型上下文窗口；省略时用默认值。模型目录在 g2-model。
    context_window: ?i64 = null,
};

pub const HarnessCancelRequest = struct {
    session_id: []const u8,
};

pub const HarnessRenameRequest = struct {
    session_id: []const u8,
    title: []const u8,
};

pub const HarnessSessionRefRequest = struct {
    session_id: []const u8,
};

pub const HarnessWorkspaceCreateRequest = struct {
    path: []const u8,
    title: ?[]const u8 = null,
};

pub const HarnessWorkspaceDirsRequest = struct {
    path: ?[]const u8 = null,
};

/// ---- Harness 输出 DTO 家族：事件编码器与历史视图共用的声明形状 ----
/// 这里只有 wire 结构，没有任何 Harness 运行时策略。
/// NDJSON 流与 ui/api/harness.ts 的 ChatStreamEvent 对齐。
/// 尝试编号隔离临时内容，工具名与展示类别独立，done 才是 turn 终态。
pub const HarnessStreamEvent = union(enum) {
    text: struct { text: []const u8, attempt_id: u32 },
    reasoning: struct { text: []const u8, attempt_id: u32 },
    final: struct { text: []const u8, attempt_id: u32 },
    response_start: struct { attempt_id: u32 },
    response_reset: struct { attempt_id: u32 },
    tool_start: struct { id: []const u8, name: []const u8, kind: []const u8, title: []const u8, input: []const u8 },
    tool_end: struct { id: []const u8, status: []const u8, output: []const u8 },
    @"error": struct { message: []const u8 },
    done: struct { stop_reason: []const u8 },
};

/// 会话列表里的一行：status 是后端生命周期词，与 ui 的 HarnessSessionStatus 对应。
pub const HarnessSessionRow = struct {
    sessionId: []const u8,
    cwd: []const u8,
    title: ?[]const u8 = null,
    archived: bool,
    pinned: bool,
    status: []const u8,
    lastStop: ?[]const u8 = null,
    lastActiveAt: ?i64 = null,
    workspaceId: ?[]const u8 = null,
};

pub const HarnessSessionsView = struct {
    sessions: []const HarnessSessionRow,
};

pub const HarnessWorkspaceRow = struct {
    workspaceId: []const u8,
    path: []const u8,
    title: []const u8,
};

pub const HarnessWorkspacesView = struct {
    workspaces: []const HarnessWorkspaceRow,
};

pub const HarnessWorkspaceCreatedView = struct {
    workspaceId: []const u8,
    path: []const u8,
    title: []const u8,
};

/// 历史投影的一行：kind 是稳定渲染键，tool* 字段仅 tool_call/tool_result 携带，
/// turn_end 额外携带 turnId/stopReason/error。
pub const HarnessHistoryMessageView = struct {
    seq: u64,
    kind: []const u8,
    turnId: ?u64 = null,
    text: []const u8 = "",
    toolCallId: ?[]const u8 = null,
    toolName: ?[]const u8 = null,
    toolKind: ?[]const u8 = null,
    toolTitle: ?[]const u8 = null,
    toolInput: ?[]const u8 = null,
    toolOutput: ?[]const u8 = null,
    toolFailed: ?bool = null,
    stopReason: ?[]const u8 = null,
    @"error": ?[]const u8 = null,
    /// 本回合实际运行耗时（毫秒）；旧历史没有可靠时间时为 null。
    elapsedMs: ?i64 = null,
};

pub const HarnessHistoryView = struct {
    messages: []const HarnessHistoryMessageView,
};

pub const HarnessDirEntryView = struct {
    name: []const u8,
    path: []const u8,
    has_children: bool,
};

pub const HarnessDirectoriesView = struct {
    home: []const u8,
    path: []const u8,
    dirs: []const HarnessDirEntryView,
};

