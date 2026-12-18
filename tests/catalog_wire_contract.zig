//! 控制面契约的 golden fixture 测试。
//!
//! `fixtures/gateway-catalog.json` 是 `GET /api/gateway/catalog` 响应形状的
//! 一份冻结样本（全部为假数据）。kymido 管理面仓持有同一份文件，两端以它
//! 作为契约漂移探测器：任一端改变线上形状（字段增删/改名/单位）都必须同时
//! 更新两份 fixture 并 bump `SyncMeta.schema_version`，否则本测试失败。
//!
//! 单位约定：`prices` 的三个字段已是内部单位/M（500_000 内部单位 = $1），
//! 解析侧不得再乘 `internal_units_per_dollar`。

const std = @import("std");
const gateway_wire = @import("gateway_wire");
const CatalogWire = gateway_wire.CatalogWire;

const fixture = @embedFile("fixtures/gateway-catalog.json");

test "目录 golden fixture 解析计数与代表性字段" {
    const a = std.testing.allocator;
    const outcome = try CatalogWire.fromJson(a, fixture);
    switch (outcome) {
        .failure => |failure| {
            defer failure.deinit(a);
            return error.UnexpectedParseFailure;
        },
        .value => |catalog| {
            var owned = catalog;
            defer owned.deinit(a);
            try std.testing.expectEqual(@as(usize, 1), owned.channels.len);
            try std.testing.expectEqual(@as(usize, 1), owned.units.len);
            // groups 顶层段已随分组退役，路由单元的 channel group 仍保留兼容语义。
            try std.testing.expectEqual(@as(usize, 1), owned.users.len);
            try std.testing.expectEqual(@as(usize, 1), owned.tokens.len);
            try std.testing.expectEqual(@as(usize, 1), owned.quotas.len);
            try std.testing.expectEqual(@as(usize, 1), owned.prices.len);
            try std.testing.expectEqual(@as(usize, 1), owned.grants.len);

            try std.testing.expectEqualStrings("demo-channel", owned.channels[0].name);

            try std.testing.expectEqualStrings("gpt-4o-mini", owned.units[0].public_model);
            try std.testing.expectEqualStrings("gpt-4o-mini", owned.units[0].upstream_model);
            try std.testing.expectEqualStrings("demo-group", owned.users[0].group);
            try std.testing.expectEqualStrings("demo-group", owned.tokens[0].record.group.?);
            // 别名层策略与边界必须出现在线上形状里：数据面靠它们选层与选器。
            try std.testing.expectEqualStrings("priority", owned.units[0].layer_strategy);
            try std.testing.expectEqualStrings("round_robin", owned.units[0].selector.?);
            try std.testing.expectEqual(@as(i64, 5), owned.units[0].priority);
            try std.testing.expect(owned.tokens[0].record.unlimited_quota);
            try std.testing.expectEqual(@as(i64, 999999), owned.quotas[0].remaining);
            try std.testing.expectApproxEqAbs(@as(f64, 500_000.0), owned.prices[0].output_per_m, 1e-6);

            // Grant 段：优先级、Access 白名单、商品价目行与预算态。
            try std.testing.expectEqualStrings("grant-demo-001", owned.grants[0].key);
            try std.testing.expectEqualStrings("user-demo-001", owned.grants[0].user_key);
            try std.testing.expectEqual(@as(i64, 5), owned.grants[0].priority);
            try std.testing.expect(owned.grants[0].expires_at == null);
            try std.testing.expectEqualStrings("model:gpt-4o*", owned.grants[0].access[0]);
            try std.testing.expectApproxEqAbs(@as(f64, 500_000.0), owned.grants[0].prices[0].output_per_m, 1e-6);
            try std.testing.expectEqual(@as(i64, 100), owned.grants[0].budgets[0].limit_value);
            try std.testing.expectEqual(@as(i64, 3), owned.grants[0].budgets[0].used_value);
        },
    }
}

test "目录 golden fixture 往返序列化保持形状" {
    const a = std.testing.allocator;
    const outcome = try CatalogWire.fromJson(a, fixture);
    switch (outcome) {
        .failure => |failure| {
            defer failure.deinit(a);
            return error.UnexpectedParseFailure;
        },
        .value => |catalog| {
            var owned = catalog;
            defer owned.deinit(a);
            const text = try owned.toJson(a);
            defer a.free(text);
            const again = try CatalogWire.fromJson(a, text);
            switch (again) {
                .failure => |failure| {
                    defer failure.deinit(a);
                    return error.UnexpectedParseFailure;
                },
                .value => |reparsed| {
                    var reparsed_owned = reparsed;
                    defer reparsed_owned.deinit(a);
                    try std.testing.expectEqual(@as(usize, 1), reparsed_owned.channels.len);
                    try std.testing.expectEqual(@as(usize, 1), reparsed_owned.units.len);
                    try std.testing.expectEqual(@as(usize, 1), reparsed_owned.tokens.len);
                    try std.testing.expectEqual(@as(usize, 1), reparsed_owned.grants.len);
                    try std.testing.expectEqualStrings("demo-channel", reparsed_owned.channels[0].name);
                    try std.testing.expectEqualStrings("gpt-4o-mini", reparsed_owned.units[0].upstream_model);
                    try std.testing.expectEqualStrings("demo-group", reparsed_owned.tokens[0].record.group.?);
                    try std.testing.expectEqualStrings("grant-demo-001", reparsed_owned.grants[0].key);
                    try std.testing.expectEqualStrings("model:gpt-4o*", reparsed_owned.grants[0].budgets[0].target);
                },
            }
        },
    }
}
