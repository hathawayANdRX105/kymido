//! 目录记录契约：管理面（g2-model）产出，内嵌网关（同进程）消费。
//!
//! 管理面（g2-model）直接构造这份纯数据结构，同进程的 apps 装配层把它转换成
//! 网关快照；不再经过控制面 HTTP 序列化。
//!
//! 单位约定：`PriceWire` 的三个价格已经是**内部计费单位 / 百万 token**
//! （`PriceRow.input_per_m` 等），管理面在写出前用 `PriceRow.fromDollars` 完成
//! 换算；数据面读入时不得再乘一次 `internal_units_per_dollar`。

const std = @import("std");
const records = @import("gateway_core").records;

const Allocator = std.mem.Allocator;

/// 一次目录投影。字符串、数组与记录全部由本结构拥有，`deinit` 负责释放。
///
/// 管理面按记录构造，装配层通过 `Catalog.fromWire` 移入引擎快照。
pub const CatalogWire = struct {
    channels: []records.ChannelRecord = &.{},
    units: []records.RouteUnitRecord = &.{},
    users: []records.UserRecord = &.{},
    tokens: []TokenWire = &.{},
    quotas: []QuotaWire = &.{},
    prices: []PriceWire = &.{},
    grants: []GrantWire = &.{},

    pub const empty: CatalogWire = .{};

    pub fn deinit(self: *CatalogWire, allocator: Allocator) void {
        freeRecordSlice(records.ChannelRecord, allocator, &self.channels);
        freeRecordSlice(records.RouteUnitRecord, allocator, &self.units);
        freeRecordSlice(records.UserRecord, allocator, &self.users);
        freeRecordSlice(TokenWire, allocator, &self.tokens);
        freeRecordSlice(QuotaWire, allocator, &self.quotas);
        freeRecordSlice(PriceWire, allocator, &self.prices);
        freeRecordSlice(GrantWire, allocator, &self.grants);
        self.* = .empty;
    }
};

/// token 快照项：hash 索引 + 记录本体 + 闸门私有的模型白名单。
pub const TokenWire = struct {
    hash: []const u8,
    record: records.TokenRecord,
    allowed_models: ?[]const []const u8 = null,

    pub fn deinit(self: *const TokenWire, allocator: Allocator) void {
        records.free(allocator, self.hash);
        self.record.deinit(allocator);
        if (self.allowed_models) |models| records.freeList(allocator, models);
    }
};

/// 一条预算快照：发放时从商品限额复制，数据面据此判定预算耗尽。
pub const GrantBudgetWire = struct {
    target: []const u8,
    unit: []const u8,
    period: []const u8,
    limit_value: i64,
    used_value: i64 = 0,
    period_start: []const u8,
    window_seconds: ?i64 = null,
    reset_at: ?[]const u8 = null,

    pub fn deinit(self: *const GrantBudgetWire, allocator: Allocator) void {
        records.free(allocator, self.target);
        records.free(allocator, self.unit);
        records.free(allocator, self.period);
        records.free(allocator, self.period_start);
        if (self.reset_at) |text| records.free(allocator, text);
    }
};

/// 商品价目行：命中 modelPattern 用商品价，否则回落 model_prices 基准价。
/// 价格同样已是内部单位/M，数据面不得再乘换算率。
pub const GrantPriceWire = struct {
    model_pattern: []const u8,
    input_per_m: f64 = 0,
    output_per_m: f64 = 0,
    cache_per_m: f64 = 0,
    multiplier: f64 = 1.0,

    pub fn deinit(self: *const GrantPriceWire, allocator: Allocator) void {
        records.free(allocator, self.model_pattern);
    }
};

/// 一条未过期的发放权益：Access 白名单 + 价格覆盖 + 预算快照。
pub const GrantWire = struct {
    key: []const u8,
    user_key: []const u8,
    product_key: []const u8,
    /// 商品优先级：数值大者优先，平级取最近发放。
    priority: i64 = 0,
    granted_at: []const u8,
    expires_at: ?[]const u8 = null,
    access: []const []const u8 = &.{},
    prices: []GrantPriceWire = &.{},
    budgets: []GrantBudgetWire = &.{},

    pub fn deinit(self: *const GrantWire, allocator: Allocator) void {
        records.free(allocator, self.key);
        records.free(allocator, self.user_key);
        records.free(allocator, self.product_key);
        records.free(allocator, self.granted_at);
        if (self.expires_at) |text| records.free(allocator, text);
        records.freeList(allocator, self.access);
        for (self.prices) |*price| price.deinit(allocator);
        if (self.prices.len != 0) allocator.free(self.prices);
        for (self.budgets) |*budget| budget.deinit(allocator);
        if (self.budgets.len != 0) allocator.free(self.budgets);
    }
};

/// token 余额快照的一行。
pub const QuotaWire = struct {
    token_key: []const u8,
    remaining: i64,

    pub fn deinit(self: *const QuotaWire, allocator: Allocator) void {
        records.free(allocator, self.token_key);
    }
};

/// 一行计价。价格字段已经是内部单位/M，线上键名保持 `PriceRow` 的字段名。
pub const PriceWire = struct {
    model: []const u8,
    group: []const u8,
    input_per_m: f64,
    output_per_m: f64,
    cache_per_m: f64,

    pub fn deinit(self: *const PriceWire, allocator: Allocator) void {
        records.free(allocator, self.model);
        records.free(allocator, self.group);
    }
};

fn freeRecordSlice(comptime T: type, allocator: Allocator, slice: *[]T) void {
    for (slice.*) |*item| item.deinit(allocator);
    allocator.free(slice.*);
    slice.* = &.{};
}
