//! 模型管理面的线上请求/视图形状。
const std = @import("std");
const core_dto = @import("core_dto");
pub const Patch = core_dto.Patch;

pub const ChannelView = struct {
    key: []const u8,
    name: []const u8,
    channel_type: []const u8,
    base_url: []const u8,
    key_count: u32,
    keys: ?[]const []const u8 = null,
    models: ?std.json.Value = null,
    groups: []const []const u8 = &.{},
    weight: i32,
    status: i16,
    tags: std.json.Value = .null,
    settings: std.json.Value = .null,
    test_model: ?[]const u8 = null,
    remark: []const u8 = "",
    created_at: []const u8 = "",
    updated_at: []const u8 = "",
};

pub const ChannelPage = struct {
    items: []const ChannelView,
    total: usize,
    page: usize,
    size: usize,
};

pub const ChannelCreateRequest = struct {
    name: []const u8,
    channel_type: []const u8 = "openai",
    base_url: []const u8,
    keys: ?[]const []const u8 = null,
    models: ?std.json.Value = null,
    test_model: ?[]const u8 = null,
    remark: []const u8 = "",
    tags: std.json.Value = .null,
    settings: std.json.Value = .null,
};

pub const ChannelUpdateRequest = struct {
    name: Patch([]const u8) = .{},
    channel_type: Patch([]const u8) = .{},
    base_url: Patch([]const u8) = .{},
    keys: Patch([]const []const u8) = .{},
    models: Patch(std.json.Value) = .{},
    test_model: Patch([]const u8) = .{},
    remark: Patch([]const u8) = .{},
    tags: Patch(std.json.Value) = .{},
    settings: Patch(std.json.Value) = .{},
};


/// 别名持有路由，渠道只提供可调度的上游模型。
pub const ModelRoute = struct {
    channel_key: []const u8,
    upstream_model: []const u8,
    weight: u32 = 1,
};

pub const ModelRouteTier = struct {
    id: []const u8,
    priority: u32 = 0,
    context_window: u64 = 0,
    /// 同层路由策略归本层所有：一个别名可在不同层使用不同选择器。
    /// `p2c` 按质量/延迟择优，`weighted_random` 按权重随机，
    /// `round_robin` 接着上次的位置轮转，`sequential` 每次从上到下。
    selector: enum { p2c, weighted_random, round_robin, sequential } = .p2c,
    routes: []const ModelRoute = &.{},
};

pub const ModelRouting = struct {
    strategy: enum { priority, context },
    tiers: []const ModelRouteTier,
};

pub const ModelView = struct {
    key: []const u8,
    alias: []const u8,
    name: []const u8,
    description: []const u8 = "",
    owner: []const u8 = "",
    model_type: []const u8 = "",
    base_url: []const u8 = "",
    llm_icon: ?[]const u8 = null,
    upstream: []const u8,
    masked_key: []const u8 = "",
    capabilities: std.json.Value = .{ .array = std.array_list.Managed(std.json.Value).init(std.heap.page_allocator) },
    speed: f64 = 0,
    rating: std.json.Value = .{ .object = .empty },
    usage_count: i64 = 0,
    max_tokens: i64 = 0,
    is_vision: bool = false,
    is_tool: bool = false,
    status: i16,
    input_per_1k: f64 = 0,
    output_per_1k: f64 = 0,
    multiplier: f64 = 1,
    context_window: ?i64 = null,
    routing: ?ModelRouting = null,
    created_at: []const u8 = "",
    updated_at: []const u8 = "",
};

pub const ModelPage = struct {
    items: []const ModelView,
    total: usize,
    page: usize,
    size: usize,
};

pub const ModelCreateRequest = struct {
    name: ?[]const u8 = null,
    description: []const u8 = "",
    alias: ?[]const u8 = null,
    upstream: []const u8,
    owner: []const u8 = "",
    api_key: ?[]const u8 = null,
    model_type: []const u8 = "",
    base_url: []const u8 = "",
    llm_icon: ?[]const u8 = null,
    capabilities: std.json.Value = .{ .array = std.array_list.Managed(std.json.Value).init(std.heap.page_allocator) },
    speed: f64 = 0,
    rating: std.json.Value = .{ .object = .empty },
    usage_count: i64 = 0,
    max_tokens: i64 = 0,
    is_vision: bool = false,
    is_tool: bool = false,
    input_per_1k: f64 = 0,
    output_per_1k: f64 = 0,
    multiplier: f64 = 1,
    context_window: ?i64 = null,
    routing: ?ModelRouting = null,
    status: i16 = 1,
};

pub const ModelUpdateRequest = struct {
    name: Patch([]const u8) = .{},
    description: Patch([]const u8) = .{},
    alias: Patch([]const u8) = .{},
    upstream: Patch([]const u8) = .{},
    owner: Patch([]const u8) = .{},
    api_key: Patch([]const u8) = .{},
    model_type: Patch([]const u8) = .{},
    base_url: Patch([]const u8) = .{},
    llm_icon: Patch([]const u8) = .{},
    capabilities: Patch(std.json.Value) = .{},
    speed: Patch(f64) = .{},
    rating: Patch(std.json.Value) = .{},
    usage_count: Patch(i64) = .{},
    max_tokens: Patch(i64) = .{},
    is_vision: Patch(bool) = .{},
    is_tool: Patch(bool) = .{},
    status: Patch(i16) = .{},
    input_per_1k: Patch(f64) = .{},
    output_per_1k: Patch(f64) = .{},
    multiplier: Patch(f64) = .{},
    context_window: Patch(i64) = .{},
    routing: Patch(ModelRouting) = .{},
};


pub const MonitorAvailabilityView = struct {
    channel_key: []const u8,
    days: i64,
    total: i64,
    ok_count: i64,
    availability: std.json.Value = .null,
    avg_latency_ms: std.json.Value = .null,
};

pub const MonitorAvailabilityPage = struct {
    items: []const MonitorAvailabilityView,
    total: usize,
    page: usize,
    size: usize,
};

pub const MonitorHistoryView = struct {
    id: []const u8,
    channel_key: []const u8,
    channel_name: []const u8,
    model: []const u8,
    status: []const u8,
    error_msg: []const u8,
    ok: bool,
    latency_ms: i64,
    error_kind: []const u8,
    message: []const u8,
    created_at: []const u8,
    status_code: std.json.Value = .null,
    first_token_ms: std.json.Value = .null,
};

pub const ChannelMonitorView = struct {
    history: []const MonitorHistoryView,
    availability: MonitorAvailabilityView,
    history_total: usize,
    history_page: usize,
    history_size: usize,
};

