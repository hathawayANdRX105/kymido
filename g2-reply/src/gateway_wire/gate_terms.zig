//! 计价词汇（写端子集）—— 从 mi-gateway 仓 `src/core/gate.zig`
//! 裁剪而来。本仓写出目录与回写用量只需要：
//!
//! - `pricing_wildcard_group`：计价通配桶名（目录加载器引用）；
//! - `internal_units_per_dollar`：内部计费单位 ↔ 美元换算率；
//! - `PriceRow` + `fromDollars`：把 `model_prices` 表的 $/M 换算成内部单位/M。
//!
//! gate.zig 的其余部分（`SharedSnapshot` / `PricingSnapshot` / `QuotaSnapshot` /
//! `estimateMaxOutputCost` 等）是数据面闸门与派发引擎的运行时机制，
//! 管理面写端不需要，故不镜像。**改动这三项时必须同步 mi-gateway 仓。**

const std = @import("std");
const records = @import("gateway_core").records;

const Allocator = std.mem.Allocator;

/// 计价基线桶名（精确组 → 本桶 → 通配桶查询的第二跳）。
pub const pricing_baseline_group = "default";

/// 计价通配桶：目录按模型统一计价时写入该桶，语义是“适用于所有组”。
pub const pricing_wildcard_group = "";

/// 内部计费单位与美元的换算率：`500_000` 内部单位 = $1（new-api 语义）。
///
/// 这是计价两侧唯一的换算来源：目录把 `model_prices` 的 **$/M** 值经
/// [`PriceRow.fromDollars`] 乘上它写进线上的 `prices`，用量回传的
/// `cost` 字段再除回它得到美元。任一侧漏掉这次换算或另写一个数，
/// 配额估算与实际计费就落在不同维度。
pub const internal_units_per_dollar: f64 = 500_000.0;

/// 一行计费。单位：“内部单位” 每 1M token（[`internal_units_per_dollar`]
/// 内部单位 = $1）。
///
/// 生产在目录加载器里用 [`fromDollars`] 把 `model_prices` 表的原始 **$/M**
/// 值换算后填充；**绝不直接把美元值放在这里**。
pub const PriceRow = struct {
    input_per_m: f64,
    output_per_m: f64,
    /// prompt 缓存读取折扣（前缀缓存命中的读）。
    cache_per_m: f64,

    /// 把目录里的 **$/M** 三元组换算成内部单位/M 的一行。
    pub fn fromDollars(input_per_m: f64, output_per_m: f64, cache_per_m: f64) PriceRow {
        return .{
            .input_per_m = input_per_m * internal_units_per_dollar,
            .output_per_m = output_per_m * internal_units_per_dollar,
            .cache_per_m = cache_per_m * internal_units_per_dollar,
        };
    }

    pub fn fromJsonValue(allocator: Allocator, value: std.json.Value) Allocator.Error!records.ParseOutcome(PriceRow) {
        const object = switch (value) {
            .object => |inner| inner,
            else => return records.failOutcome(PriceRow, allocator, "price row: expected a JSON object", .{}),
        };

        return .{ .value = .{
            .input_per_m = records.jsonGetFloat(object, "input_per_m") orelse 0.0,
            .output_per_m = records.jsonGetFloat(object, "output_per_m") orelse 0.0,
            .cache_per_m = records.jsonGetFloat(object, "cache_per_m") orelse 0.0,
        } };
    }

    pub fn toJson(self: *const PriceRow, allocator: Allocator) Allocator.Error![]u8 {
        return std.json.Stringify.valueAlloc(allocator, self.*, .{});
    }
};

test "PriceRow.fromDollars 换算到内部单位" {
    const row = PriceRow.fromDollars(1.0, 2.0, 0.5);
    try std.testing.expectEqual(@as(f64, 500_000.0), row.input_per_m);
    try std.testing.expectEqual(@as(f64, 1_000_000.0), row.output_per_m);
    try std.testing.expectEqual(@as(f64, 250_000.0), row.cache_per_m);
}
