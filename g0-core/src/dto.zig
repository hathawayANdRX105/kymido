const std = @import("std");
const core = @import("core");

/// Patch 保留 JSON 字段“省略”和“显式 null”的区别。std.json 解析后
/// 普通的 ?T 做不到这一点，导致可空更新（token 分组/过期、模型上下文窗口、
/// 渠道测试模型）失真。
pub fn Patch(comptime T: type) type {
    return struct {
        inner: union(enum) { missing, set: T, clear } = .missing,

        pub fn set(value: T) @This() {
            return .{ .inner = .{ .set = value } };
        }
        pub fn clear() @This() {
            return .{ .inner = .clear };
        }
        pub fn isSet(self: @This()) bool {
            return self.inner == .set;
        }
        pub fn resolve(self: @This(), current: T) T {
            return switch (self.inner) {
                .set => |value| value,
                .missing, .clear => current,
            };
        }
        pub fn resolveNullable(self: @This(), current: ?T) ?T {
            return switch (self.inner) {
                .set => |value| value,
                .clear => null,
                .missing => current,
            };
        }

        pub fn jsonParse(allocator: std.mem.Allocator, source: anytype, options: std.json.ParseOptions) !@This() {
            if (try source.peekNextTokenType() == .null) {
                _ = try source.next();
                return clear();
            }
            return set(try std.json.innerParse(T, allocator, source, options));
        }
        pub fn jsonParseFromValue(allocator: std.mem.Allocator, source: std.json.Value, options: std.json.ParseOptions) !@This() {
            if (source == .null) return clear();
            return set(try std.json.innerParseFromValue(T, allocator, source, options));
        }
    };
}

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

pub const AdminUserView = struct {
    key: []const u8,
    username: []const u8,
    display_name: []const u8,
    email: []const u8,
    quota: i64 = 0,
    used_quota: i64 = 0,
    auth_version: i64 = 1,
    status: i16,
    role: i16,
    created_at: []const u8 = "",
};

pub const AdminUserPage = struct {
    items: []const AdminUserView,
    total: usize,
    page: usize,
    size: usize,
};

pub const CreateUserRequest = struct {
    username: []const u8,
    password: []const u8,
    email: ?[]const u8 = null,
    role: i16 = 1,
    quota: i64 = 0,
    aff_code: ?[]const u8 = null,
};

pub const ManageUserAction = enum { enable, disable, set_role, adjust_quota, reset_password };

pub const ManageUserRequest = struct {
    key: []const u8,
    action: ManageUserAction,
    value: ?[]const u8 = null,
};

pub const UpdateSelfRequest = struct {
    display_name: ?[]const u8 = null,
    original_password: ?[]const u8 = null,
    new_password: ?[]const u8 = null,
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

pub const PresetView = struct {
    key: []const u8,
    kind: []const u8,
    name: []const u8,
    body: []const u8,
    format: []const u8 = "text",
    created_at: []const u8 = "",
    updated_at: []const u8 = "",
};

pub const PresetPage = struct {
    items: []const PresetView,
    total: usize,
    page: usize,
    size: usize,
};

pub const UsageView = struct {
    id: []const u8,
    model: []const u8,
    token_key: []const u8 = "",
    channel_key: []const u8 = "",
    token_name: []const u8 = "",
    client_type: []const u8 = "",
    reasoning_effort: []const u8 = "",
    status_code: i64 = 0,
    first_token_ms: i64 = 0,
    is_stream: i64 = 0,
    prompt: i64,
    completion: i64,
    cached_tokens: i64 = 0,
    total_tokens: i64,
    cost: f64,
    duration_ms: i64,
    created_at: []const u8,
};

pub const UsagePage = struct {
    items: []const UsageView,
    total: usize,
    page: usize,
    size: usize,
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

pub const TokenView = struct {
    key: []const u8,
    user_key: []const u8,
    name: []const u8,
    key_preview: []const u8,
    quota: i64 = 0,
    unlimited_quota: bool = false,
    used_quota: i64 = 0,
    expires_at: ?[]const u8 = null,
    status: i16 = 1,
    created_at: []const u8 = "",
    updated_at: []const u8 = "",
};

pub const TokenPage = struct {
    items: []const TokenView,
    total: usize,
    page: usize,
    size: usize,
};

pub const RuntimeInfo = struct {
    version: []const u8,
    os: []const u8,
    arch: []const u8,
    hostname: []const u8,
};
pub const UptimeInfo = struct { started_at: []const u8, uptime_seconds: i64 };
pub const MemoryInfo = struct {
    process_rss_bytes: u64,
    process_virt_bytes: u64,
    system_total_bytes: u64,
    system_used_bytes: u64,
    system_available_bytes: u64,
};
pub const CpuInfo = struct {
    num_cpus: usize,
    load_avg_1m: std.json.Value = .null,
    load_avg_5m: std.json.Value = .null,
    load_avg_15m: std.json.Value = .null,
};
pub const DatabaseInfo = struct { status: []const u8, pool_size: usize, idle_connections: usize };
pub const EntityCounts = struct {
    users: i64,
    channels: i64,
    active_channels: i64,
    models: i64,
    tokens: i64,
};
pub const SystemInfoView = struct {
    runtime: RuntimeInfo,
    uptime: UptimeInfo,
    memory: MemoryInfo,
    cpu: CpuInfo,
    database: DatabaseInfo,
    counts: EntityCounts,
};

pub const OptionView = struct {
    key: []const u8,
    value: []const u8,
    updated_at: []const u8,
};
pub const OptionPage = struct {
    items: []const OptionView,
    total: usize,
    page: usize,
    size: usize,
};

pub const TokenCreateRequest = struct {
    name: []const u8,
    quota: i64 = 0,
    unlimited_quota: bool = false,
    expires_at: ?[]const u8 = null,
    status: i16 = 1,
};
pub const TokenUpdateRequest = struct {
    name: Patch([]const u8) = .{},
    quota: Patch(i64) = .{},
    unlimited_quota: Patch(bool) = .{},
    expires_at: Patch([]const u8) = .{},
    status: Patch(i16) = .{},
};
pub const TokenCreateResult = struct { plaintext: []const u8, token: TokenView };
pub const TokenRegenerateResult = struct { plaintext: []const u8, token: TokenView };

pub const UserView = struct {
    key: []const u8,
    username: []const u8,
    display_name: []const u8,
    email: []const u8,
    quota: i64 = 0,
    used_quota: i64 = 0,
    role: i16,
    status: i16,
    auth_version: i64,
    created_at: []const u8 = "",
};

pub const CurrencyView = struct {
    code: []const u8,
    name: []const u8,
    internal_rate: f64,
    enabled: bool,
    remark: []const u8 = "",
    symbol: []const u8 = "",
    kind: []const u8 = "points",
    precision: i16 = 2,
};
pub const CurrencyPage = struct { items: []const CurrencyView, total: usize, page: usize, size: usize };
pub const CurrencyUpsertResult = struct { currency: CurrencyView };

pub const RedemptionView = struct {
    key: []const u8,
    code_preview: []const u8,
    quota: i64,
    status: i16,
    product_key: ?[]const u8 = null,
    redeemed_by: ?[]const u8 = null,
    redeemed_at: ?[]const u8 = null,
    created_at: []const u8,
};
pub const RedemptionPage = struct { items: []const RedemptionView, total: usize, page: usize, size: usize };
/// 生成兑换码：quota 与 product_key 互斥（额度码给配额，商品码发权益）。
pub const GenerateRedemptionsRequest = struct { quota: i64, count: usize, product_key: ?[]const u8 = null };
pub const GenerateRedemptionsResult = struct { codes: []const []const u8 };
pub const RedeemCodeRequest = struct { key: []const u8 };
pub const RedeemResult = struct { quota: i64, success: bool, grant: ?GrantView = null };

pub const SubscriptionView = struct {
    key: []const u8,
    name: []const u8,
    id: ?i64 = null,
    description: ?[]const u8 = null,
    price: ?f64 = null,
    currency: []const u8,
    currency_price: ?f64 = null,
    payment_method: ?[]const u8 = null,
    /// 关联商品：非空时购买发放该商品的权益。
    product_key: ?[]const u8 = null,
    /// 售卖形态：one_time 买断 / recurring 周期。
    selling_form: []const u8 = "recurring",

    period_val: ?i64 = null,
    period_unit: ?[]const u8 = null,
    reset_cycle: ?[]const u8 = null,
    priority: ?i64 = null,
    enabled: ?bool = null,
    allow_redeem: ?bool = null,
    allow_wallet: ?bool = null,
    max_per_user: ?i64 = null,
    sort_order: ?i64 = null,
    stripe_price_id: ?[]const u8 = null,
    creem_product_id: ?[]const u8 = null,
    waffo_product_id: ?[]const u8 = null,
    quota: ?i64 = null,
    created_at: []const u8,
    updated_at: []const u8,
};
pub const SubscriptionPage = struct { items: []const SubscriptionView, total: usize, page: usize, size: usize };
pub const SubscriptionUpsertRequest = struct {
    name: []const u8,
    price: []const u8,
    currency: []const u8,
    duration_days: i64,
    quota: i64,
    product_key: ?[]const u8 = null,
    selling_form: ?[]const u8 = null,

    max_purchases: ?i64 = null,
    enabled: ?bool = null,
};
pub const SubscriptionUpsertResult = struct { subscription: SubscriptionView };
/// 购买结果：发放的权益与订单号。
pub const PurchaseResult = struct { grant: GrantView, order_id: []const u8 };

pub const UserBalanceView = struct {
    currency_code: []const u8,
    amount: f64,
    symbol: []const u8,
    frozen_amount: f64,
};
pub const WalletView = struct {
    user_key: []const u8,
    aff_code: ?[]const u8,
    balances: []const UserBalanceView,
    available_i64: i64,
};
pub const WalletResult = struct { wallet: WalletView };
pub const AffiliateOverviewView = struct { user_key: []const u8, invite_count: i64, total_reward: f64 };
pub const AffiliateOverviewResult = struct { overview: AffiliateOverviewView };
pub const InviteeView = struct { user_key: []const u8, name: []const u8, joined_at: []const u8, reward: f64 };
pub const InviteeListResult = struct { items: []const InviteeView };
pub const TopupOrderView = struct {
    key: []const u8,
    currency: []const u8,
    amount: f64,
    state: []const u8,
    provider: []const u8,
    /// 订单种类：topup 充值 / purchase 购买商品。
    kind: []const u8 = "topup",
    product_key: ?[]const u8 = null,
    subscription_key: ?[]const u8 = null,
    created_at: []const u8,
};
pub const TopupOrderListResult = struct { items: []const TopupOrderView };
pub const OpenTopupRequest = struct {
    user_key: []const u8,
    currency: []const u8,
    amount: f64,
    provider: ?[]const u8 = null,
};
pub const TopupOrderResult = struct { order_id: []const u8, payment_url: ?[]const u8 = null };

/// 权益预算行：某 target 在某周期内的上限与已用量（发放时从商品限额快照而来）。
pub const GrantBudgetView = struct {
    target: []const u8,
    unit: []const u8,
    period: []const u8,
    limit_value: i64,
    used_value: i64 = 0,
    period_start: []const u8,
    window_seconds: ?i64 = null,
    reset_at: ?[]const u8 = null,
};

/// 权益视图：一次商品发放的只读投影，附带预算消耗。
pub const GrantView = struct {
    key: []const u8,
    user_key: []const u8,
    product_key: []const u8,
    category: []const u8,
    product_name: []const u8,
    source: []const u8,
    granted_at: []const u8,
    expires_at: ?[]const u8 = null,
    revoked_at: ?[]const u8 = null,
    budgets: []const GrantBudgetView = &.{},
};

/// 权益分页信封。
pub const GrantPage = struct { items: []const GrantView, total: usize, page: usize, size: usize };

/// 管理员发放权益请求。
pub const GrantIssueRequest = struct { user_key: []const u8, product_key: []const u8 };

/// 商品访问资源行：空列表表示不限制，pattern 沿用尾部 `*` 通配语义。
pub const ProductAccessView = struct {
    resource: []const u8,
};

/// 商品消费限额行：多条限额按 AND 语义独立扣减。
pub const ProductLimitView = struct {
    target: []const u8,
    unit: []const u8,
    limit_value: i64,
    period: []const u8,
    window_seconds: ?i64 = null,
};

/// 商品价格行：命中 model_pattern 用商品价，否则落 model_prices 基准价。
pub const ProductPriceView = struct {
    model_pattern: []const u8,
    currency_code: []const u8,
    input_per_m: ?f64 = null,
    output_per_m: ?f64 = null,
    cache_per_m: ?f64 = null,
    multiplier: f64 = 1,
};

/// 商品目录条目的线上视图：主表一行加三张子表的行。
pub const ProductView = struct {
    key: []const u8,
    category: []const u8,
    name: []const u8,
    description: []const u8 = "",
    priority: i64 = 0,
    auto_grant: bool = false,
    visibility: []const u8 = "public",
    status: i16 = 1,
    validity_kind: []const u8 = "never",
    validity_seconds: ?i64 = null,
    expires_at: ?[]const u8 = null,
    credit_units: i64 = 0,
    access: []const ProductAccessView = &.{},
    limits: []const ProductLimitView = &.{},
    prices: []const ProductPriceView = &.{},
    created_at: []const u8 = "",
    updated_at: []const u8 = "",
};

/// 商品创建与更新请求：子表按全量替换语义提交。
pub const ProductUpsertRequest = struct {
    category: []const u8,
    name: []const u8,
    description: []const u8 = "",
    priority: i64 = 0,
    auto_grant: bool = false,
    visibility: []const u8 = "public",
    status: i16 = 1,
    validity_kind: []const u8 = "never",
    validity_seconds: ?i64 = null,
    expires_at: ?[]const u8 = null,
    credit_units: i64 = 0,
    access: []const ProductAccessView = &.{},
    limits: []const ProductLimitView = &.{},
    prices: []const ProductPriceView = &.{},
};

/// 商品分页信封。
pub const ProductPage = struct {
    items: []const ProductView,
    total: usize,
    page: usize,
    size: usize,
};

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
    /// 选择的渠道/上游模型与思考程度；省略时沿用 harness 进程默认。
    channel_key: ?[]const u8 = null,
    model: ?[]const u8 = null,
    thinking: ?[]const u8 = null,
};

pub const HarnessCancelRequest = struct {
    session_id: []const u8,
};

/// 一个渠道下可被 Harness 使用的模型及其能力上限。
pub const HarnessModelView = struct {
    /// 上游 id，实际发给上游。
    model: []const u8,
    /// 展示名（channel.models[].alias）。
    alias: []const u8 = "",
    context_window: i64 = 128000,
    output_max: i64 = 0,
    efforts: []const []const u8 = &.{},
    supports_text: bool = true,
    supports_vision: bool = false,
    /// 是否已在 mi-harness 中显式配置；否则显示默认值。
    configured: bool = false,
};

pub const HarnessChannelView = struct {
    key: []const u8,
    name: []const u8,
    /// 渠道图标预设 id（settings.icon）；空串表示按顺序取默认图标。
    icon: []const u8 = "",
    channel_type: []const u8,
    base_url: []const u8,
    models: []const HarnessModelView,
    /// 密钥数量（不暴露密钥内容）。
    key_count: usize = 0,
    /// 渠道自定义请求头（settings.headers）。
    headers: std.json.Value = .null,
};

pub const HarnessSelectionView = struct {
    channel_key: []const u8 = "",
    model: []const u8 = "",
    thinking: []const u8 = "off",
};

/// 模型菜单与配置面板共用的组合视图。
pub const HarnessModelsView = struct {
    channels: []const HarnessChannelView,
    selected: HarnessSelectionView,
};

pub const HarnessModelSaveRequest = struct {
    channel_key: []const u8,
    model: []const u8,
    context_window: i64 = 128000,
    output_max: i64 = 0,
    efforts: []const []const u8 = &.{},
    supports_text: bool = true,
    supports_vision: bool = false,
};

pub const HarnessModelSelectRequest = struct {
    channel_key: []const u8,
    model: []const u8,
    thinking: []const u8 = "off",
};

/// 渠道连接信息的更新：只传要改的字段，headers 由服务端合并进 settings。
pub const HarnessChannelSaveRequest = struct {
    channel_key: []const u8,
    name: ?[]const u8 = null,
    base_url: ?[]const u8 = null,
    keys: ?[]const []const u8 = null,
    channel_type: ?[]const u8 = null,
    headers: ?std.json.Value = null,
    icon: ?[]const u8 = null,
};

pub const ForumChannelView = struct {
    key: []const u8,
    name: []const u8,
    created_at: []const u8,
};

pub const ForumChannelPage = struct {
    items: []const ForumChannelView,
    total: usize,
    page: usize,
    size: usize,
};

pub const ForumChannelCreateRequest = struct { name: []const u8 };

pub const ForumPostSummary = struct {
    key: []const u8,
    channel_key: []const u8,
    title: []const u8,
    /// 作者展示名；账号已删除时为空串。
    author_name: []const u8,
    view_count: i64,
    reply_count: i64,
    created_at: []const u8,
};

pub const ForumPostDetail = struct {
    key: []const u8,
    channel_key: []const u8,
    title: []const u8,
    body: []const u8,
    /// 作者展示名；账号已删除时为空串。
    author_name: []const u8,
    view_count: i64,
    reply_count: i64,
    created_at: []const u8,
};

pub const ForumPostPage = struct {
    items: []const ForumPostSummary,
    total: usize,
    page: usize,
    size: usize,
};

pub const ForumPostCreateRequest = struct {
    title: []const u8,
    body: []const u8,
};

pub const ForumCommentView = struct {
    key: []const u8,
    post_key: []const u8,
    body: []const u8,
    created_at: []const u8,
};

pub const ForumCommentPage = struct {
    items: []const ForumCommentView,
    total: usize,
    page: usize,
    size: usize,
};

pub const ForumCommentCreateRequest = struct { body: []const u8 };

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

pub const HarnessModelsSelectedView = struct {
    selected: HarnessSelectionView,
};

pub const HarnessModelsChannelSavedView = struct {
    channel: HarnessChannelView,
};

pub fn channelView(c: core.Channel) ChannelView {
    return .{
        .key = c.key,
        .name = c.name,
        .channel_type = c.channel_type,
        .base_url = c.base_url,
        .key_count = c.key_count,
        .groups = c.groups,
        .weight = c.weight,
        .status = c.status,
        .tags = c.tags,
        .settings = c.settings,
        .test_model = c.test_model,
        .remark = c.remark,
        .created_at = c.created_at,
        .updated_at = c.updated_at,
    };
}

test "Patch 区分省略、设置和显式 null" {
    const omitted = try std.json.parseFromSliceLeaky(struct { value: Patch([]const u8) = .{} }, std.testing.allocator, "{}", .{});
    try std.testing.expect(omitted.value.inner == .missing);
    const parsed = try std.json.parseFromSliceLeaky(struct { value: Patch([]const u8) = .{} }, std.testing.allocator, "{\"value\":null}", .{});
    try std.testing.expect(parsed.value.inner == .clear);
    const set = try std.json.parseFromSliceLeaky(struct { value: Patch([]const u8) = .{} }, std.testing.allocator, "{\"value\":\"x\"}", .{});
    try std.testing.expectEqualStrings("x", set.value.resolveNullable("old").?);
    try std.testing.expect(parsed.value.resolveNullable("old") == null);
}

test "渠道写请求拒绝未知字段而不是丢弃" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    try std.testing.expectError(error.UnknownField, std.json.parseFromSliceLeaky(
        ChannelCreateRequest,
        a,
        "{\"name\":\"n\",\"base_url\":\"https://x\",\"typo\":1}",
        .{},
    ));
    const update = try std.json.parseFromSliceLeaky(
        ChannelUpdateRequest,
        a,
        "{\"test_model\":null,\"remark\":\"updated\"}",
        .{},
    );
    try std.testing.expect(update.test_model.resolveNullable("old") == null);
    try std.testing.expectEqualStrings("updated", update.remark.resolve("old"));
}

test "token 更新可显式清空过期时间" {
    const req = try std.json.parseFromSliceLeaky(TokenUpdateRequest, std.testing.allocator, "{\"expires_at\":null,\"status\":0}", .{});
    try std.testing.expect(req.expires_at.resolveNullable("2030-01-01T00:00:00Z") == null);
    try std.testing.expectEqual(@as(i16, 0), req.status.resolve(1));
}

test "视图投影完整渠道记录" {
    const v = channelView(.{ .key = "c1", .name = "main", .channel_type = "openai", .base_url = "http://x", .key_count = 2, .status = 1, .weight = 10 });
    try std.testing.expectEqualStrings("main", v.name);
    try std.testing.expectEqual(@as(i32, 10), v.weight);
}

test "创建渠道的默认值仍可解码" {
    const r = try std.json.parseFromSliceLeaky(ChannelCreateRequest, std.testing.allocator, "{\"name\":\"n\",\"base_url\":\"http://b\"}", .{});
    try std.testing.expectEqualStrings("openai", r.channel_type);
}

test "错误信封编码错误码" {
    const e = core.Error{ .code = .no_candidate, .message = "not found" };
    var buf: [256]u8 = undefined;
    var w: std.Io.Writer = .fixed(&buf);
    try std.json.Stringify.value(e, .{ .emit_null_optional_fields = false }, &w);
    try std.testing.expect(std.mem.indexOf(u8, w.buffered(), "\"no_candidate\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, w.buffered(), "\"not found\"") != null);
}
