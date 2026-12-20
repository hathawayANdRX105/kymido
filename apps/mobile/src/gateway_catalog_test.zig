const std = @import("std");

test "Catalog.fromWire 校验并移入路由单元、价格与容量" {
    const catalog_mod = @import("gateway_catalog.zig");
    const assembly = @import("gateway_assembly");
    const gateway_core = @import("gateway_core");
    const catalog_wire = @import("catalog_wire");

    const a = std.testing.allocator;
    var wire = catalog_wire.CatalogWire{
        .channels = try a.alloc(gateway_core.ChannelRecord, 1),
        .units = try a.alloc(gateway_core.RouteUnitRecord, 1),
        .prices = try a.alloc(catalog_wire.PriceWire, 1),
    };
    wire.channels[0] = .{
        .meta = .{ .key = try a.dupe(u8, "ch-1"), .schema_version = 3, .logical_version = 0, .origin = try a.dupe(u8, "db"), .updated_at = .epoch },
        .name = try a.dupe(u8, "Primary"),
        .provider_type = try a.dupe(u8, "openai-responses"),
        .base_url = try a.dupe(u8, "https://up.example/v1"),
        .keys = try a.alloc(gateway_core.records.ChannelKey, 1),
        .max_concurrency = 4,
        .status = 1,
    };
    wire.channels[0].keys[0] = .{ .index = 0, .secret = try a.dupe(u8, "sk-a"), .rpm_limit = 0 };

    wire.units[0] = .{
        .meta = .{ .key = try a.dupe(u8, "unit-1"), .schema_version = 5, .logical_version = 0, .origin = try a.dupe(u8, "db"), .updated_at = .epoch },
        .group = try a.dupe(u8, "default"),
        .public_model = try a.dupe(u8, "gpt-public"),
        .channel_key = try a.dupe(u8, "ch-1"),
        .key_index = 0,
        .upstream_model = try a.dupe(u8, "gpt-real"),
        .layer_strategy = try a.dupe(u8, "priority"),
        .selector = try a.dupe(u8, "round_robin"),
        .priority = 5,
        .context_window = 0,
        .weight = 2,
        .status = 1,
    };
    wire.prices[0] = .{
        .model = try a.dupe(u8, "gpt-real"),
        .group = try a.dupe(u8, ""),
        .input_per_m = 1_250_000,
        .output_per_m = 5_000_000,
        .cache_per_m = 250_000,
    };

    var catalog = try catalog_mod.Catalog.fromWire(a, &wire);
    defer catalog.deinit(a);
    // 成功转移：源的切片被清空，wire.deinit 仍安全。
    wire.deinit(a);

    try std.testing.expectEqual(@as(usize, 1), catalog.dispatch.channelCount());
    try std.testing.expectEqual(@as(usize, 1), catalog.dispatch.unitCount());
    const unit = catalog.dispatch.allUnits()[0];
    try std.testing.expectEqualStrings("gpt-public", unit.public_model);
    try std.testing.expectEqualStrings("priority", unit.layer_strategy);
    try std.testing.expectEqualStrings("round_robin", unit.selector.?);
    try std.testing.expectEqual(@as(f64, 5_000_000), catalog.pricing.lookup("gpt-real", "default").?.output_per_m);
    try std.testing.expectEqual(@as(f64, 1_250_000), catalog.pricing.lookup("gpt-real", "").?.input_per_m);
    try std.testing.expectEqual(@as(usize, 0), catalog.tokens.count());
    _ = assembly;
}

test "Catalog.fromWire 拒绝未知分层策略" {
    const catalog_mod = @import("gateway_catalog.zig");
    const gateway_core = @import("gateway_core");
    const catalog_wire = @import("catalog_wire");

    const a = std.testing.allocator;
    var wire = catalog_wire.CatalogWire{
        .units = try a.alloc(gateway_core.RouteUnitRecord, 1),
    };
    wire.units[0] = .{
        .meta = .{ .key = try a.dupe(u8, "unit-1"), .schema_version = 5, .logical_version = 0, .origin = try a.dupe(u8, "db"), .updated_at = .epoch },
        .group = try a.dupe(u8, "default"),
        .public_model = try a.dupe(u8, "m"),
        .channel_key = try a.dupe(u8, "ch"),
        .key_index = 0,
        .upstream_model = try a.dupe(u8, "m"),
        .layer_strategy = try a.dupe(u8, "unknown"),
        .weight = 1,
        .status = 1,
    };
    defer wire.deinit(a);
    try std.testing.expectError(error.InvalidLayerStrategy, catalog_mod.Catalog.fromWire(a, &wire));
}
