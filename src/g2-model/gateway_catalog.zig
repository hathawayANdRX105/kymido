//! 管理面目录导出。
//!
//! 本文件是唯一的“数据库 → 内嵌网关目录”投影：仅启用渠道、模型价格与路由单元，
//! 产出 `catalog_wire.CatalogWire`，由 apps 的同进程 loader 转成网关快照。
//!
//! 整次读取借用一条连接；本文件不打开连接池、不起线程，也不知道 HTTP 的存在。
//!
//! 线上路由单元已按 `(渠道, key 下标, 兼容分组, 公开模型)` 展开；价格在本层把
//! 数据库的 `$/M` 列换算成“内部单位 / 百万 token”，因为数据面永远看不到
//! 美元列。

const std = @import("std");
const dto = @import("dto.zig");
const db = @import("db");
const db_rows = @import("db_row_values");
const values = @import("helper");
const gateway_core = @import("gateway_core");
const control_wire = @import("catalog_wire");

const Allocator = std.mem.Allocator;
const CatalogWire = control_wire.CatalogWire;
const ChannelRecord = gateway_core.ChannelRecord;
const RouteUnitRecord = gateway_core.RouteUnitRecord;
const PriceWire = control_wire.PriceWire;

/// `channel.settings.max_concurrency` 缺省时的单渠道并发。
const fallback_max_concurrency: u32 = 32;
/// 加载器只产生一种记录形状；引擎仅用它做诊断比较。
const schema_version: u32 = 3;
/// 5：路由单元携带别名层策略与边界（`layerStrategy`/`selector`/`priority`/
/// `contextWindow`）。4 及更早的目录没有这三项，数据面按渠道级优先级回退。
const route_schema_version: u32 = 5;
/// 记录来自数据库行，而不是同步对端。
const origin = "db";
/// 所有已加载路由单元的状态；把字面含义收敛在这里，展开处不再重复。
const enabled_status = gateway_core.status_enabled;

const AliasRoutingPlans = std.ArrayListUnmanaged(AliasRoutingPlan);
const AliasNames = std.StringHashMapUnmanaged(void);
const ChannelIndex = std.StringHashMapUnmanaged(*const ChannelRecord);
const ChannelRouteSources = std.StringHashMapUnmanaged(ChannelRouteSource);

const AliasRoutingPlan = struct {
    key: []const u8,
    alias: []const u8,
    status: i64,
    routing: std.json.Parsed(?dto.ModelRouting),

    fn deinit(self: *const AliasRoutingPlan, a: Allocator) void {
        a.free(self.key);
        a.free(self.alias);
        self.routing.deinit();
    }
};

const ChannelRouteSource = struct {
    models: []ParsedModel,
    upstream_models: std.StringHashMapUnmanaged(void),
};

/// 通过 `conn` 读取全部目录行，返回拥有所有权的线上目录。
///
/// 调用方必须保证连接唯一：六次读取同属一个租约，管理面才不会在两次读取之间
/// 发布撕裂视图。
pub fn load(a: Allocator, conn: *db.engine.Conn) !CatalogWire {
    // harness-only 形态：没有 user/billing 表；目录只含渠道、路由单元与模型价格。
    var prices: std.ArrayListUnmanaged(PriceWire) = .empty;
    errdefer deinitList(PriceWire, a, &prices);
    var channels: std.ArrayListUnmanaged(ChannelRecord) = .empty;
    errdefer deinitList(ChannelRecord, a, &channels);
    var units: std.ArrayListUnmanaged(RouteUnitRecord) = .empty;
    errdefer deinitList(RouteUnitRecord, a, &units);
    var route_sources: ChannelRouteSources = .empty;
    defer deinitChannelRouteSources(a, &route_sources);

    try loadPrices(a, conn, &prices);
    try loadChannels(a, conn, &channels, &units, &route_sources);
    try applyAliasRouting(a, conn, channels.items, &units, &route_sources);

    var wire = CatalogWire.empty;
    var committed = false;
    errdefer if (!committed) wire.deinit(a);

    wire.channels = try channels.toOwnedSlice(a);
    wire.units = try units.toOwnedSlice(a);
    wire.prices = try prices.toOwnedSlice(a);

    committed = true;
    return wire;
}

fn deinitList(comptime T: type, a: Allocator, list: *std.ArrayListUnmanaged(T)) void {
    for (list.items) |*item| item.deinit(a);
    list.deinit(a);
}

fn loadPrices(a: Allocator, conn: *db.engine.Conn, out: *std.ArrayListUnmanaged(PriceWire)) !void {
    const rows = try conn.query(a, comptime db.sql(
        \\SELECT model, input, output, cache
        \\FROM model_prices
    ), .{});
    defer db.freeRows(a, rows);

    for (rows) |row| {
        // `model_prices` 按模型统一定价，因此用通配分组保留未来“按分组定价”
        // 的形状，而不是在这里臆造一个分组名。
        const price = gateway_core.gate.PriceRow.fromDollars(
            try row.getReal("input"),
            try row.getReal("output"),
            try row.getReal("cache"),
        );
        var wire = PriceWire{
            .model = try a.dupe(u8, try row.getText("model")),
            .group = "",
            .input_per_m = price.input_per_m,
            .output_per_m = price.output_per_m,
            .cache_per_m = price.cache_per_m,
        };
        var wire_owned = true;
        defer if (wire_owned) wire.deinit(a);

        wire.group = try a.dupe(u8, gateway_core.gate.pricing_wildcard_group);
        try out.append(a, wire);
        wire_owned = false;
    }
}

fn loadChannels(
    a: Allocator,
    conn: *db.engine.Conn,
    channels: *std.ArrayListUnmanaged(ChannelRecord),
    units: *std.ArrayListUnmanaged(RouteUnitRecord),
    route_sources: *ChannelRouteSources,
) !void {
    const rows = try conn.query(a, comptime db.sql(
        \\SELECT CAST(key AS TEXT) AS key, name, channel_type, base_url, keys, models, weight,
        \\       status, settings
        \\FROM channel
        \\WHERE status = 1
        \\ORDER BY created_at, key
    ), .{});
    defer db.freeRows(a, rows);

    for (rows) |row| {
        const key = try row.getText("key");

        const models_text = try row.getText("models");
        const models = try parseModels(a, models_text);
        var models_owned = true;
        defer if (models_owned) freeModels(a, models);

        var route_source = try indexChannelModels(a, models);
        models_owned = false;
        var route_source_owned = true;
        defer if (route_source_owned) deinitChannelRouteSource(a, &route_source);

        const parsed_settings = try parseSettings(a, try row.getText("settings"));
        var settings_owned = true;
        defer if (settings_owned) parsed_settings.value.deinit(a);

        const weight: u32 = @intCast(@max(0, try row.getInt("weight")));

        var record = ChannelRecord{
            .meta = try meta(a, key, schema_version),
            .name = "",
            .provider_type = "",
            .base_url = "",
            .keys = &.{},
            .max_concurrency = fallback_max_concurrency,
            .status = 0,
            .settings = .{},
        };
        var record_owned = true;
        defer if (record_owned) record.deinit(a);

        record.max_concurrency = parsed_settings.max_concurrency orelse fallback_max_concurrency;
        record.status = @intCast(try row.getInt("status"));
        record.name = try a.dupe(u8, try row.getText("name"));
        record.provider_type = try a.dupe(u8, try row.getText("channel_type"));
        record.base_url = try a.dupe(u8, try row.getText("base_url"));
        record.keys = try parseChannelKeys(a, try row.getText("keys"));
        record.settings = parsed_settings.value;
        settings_owned = false;

        // Group rows are retired; every unit prices in the baseline compatibility group.
        try expandUnits(a, units, key, &record, weight, route_source.models);
        try channels.append(a, record);
        record_owned = false;

        try route_sources.put(a, record.meta.key, route_source);
        route_source_owned = false;
    }
}

/// 把一个渠道展开成 `(key 下标, 公开模型)` 路由单元；计价桶恒为 baseline 组。
fn expandUnits(
    a: Allocator,
    units: *std.ArrayListUnmanaged(RouteUnitRecord),
    channel_key: []const u8,
    record: *const ChannelRecord,
    weight: u32,
    models: []const ParsedModel,
) !void {
    for (record.keys, 0..) |_, key_index| {
        for (models) |model| {
            var unit = RouteUnitRecord{
                .meta = try meta(a, channel_key, route_schema_version),
                .group = "",
                .public_model = "",
                .channel_key = "",
                .key_index = @intCast(key_index),
                .upstream_model = "",
                .weight = weight,
                .status = enabled_status,
            };
            var unit_owned = true;
            defer if (unit_owned) unit.deinit(a);

            unit.group = try a.dupe(u8, gateway_core.gate.pricing_baseline_group);
            unit.public_model = try a.dupe(u8, model.alias);
            unit.channel_key = try a.dupe(u8, channel_key);
            unit.upstream_model = try a.dupe(u8, model.upstream);

            try units.append(a, unit);
            unit_owned = false;
        }
    }
}

fn applyAliasRouting(
    a: Allocator,
    conn: *db.engine.Conn,
    channels: []const ChannelRecord,
    units: *std.ArrayListUnmanaged(RouteUnitRecord),
    route_sources: *ChannelRouteSources,
) !void {
    const plans = try loadAliasRoutingPlans(a, conn);
    defer {
        for (plans) |plan| plan.deinit(a);
        a.free(plans);
    }
    if (plans.len == 0) return;

    var replaced_aliases: AliasNames = .empty;
    defer replaced_aliases.deinit(a);

    for (plans) |plan| try replaced_aliases.put(a, plan.alias, {});

    // 替换集合一次性收集，避免每个别名都重新压缩整份旧目录。
    removeLegacyAliasUnits(a, units, &replaced_aliases);

    var channel_index = try indexChannels(a, channels);
    defer channel_index.deinit(a);

    // 路由扩展只做内存索引查询，不再按每条 route 往返数据库。
    for (plans) |plan| {
        if (plan.status != enabled_status) continue;
        try appendAliasRoutingUnits(a, units, &channel_index, route_sources, plan);
    }
}

fn loadAliasRoutingPlans(a: Allocator, conn: *db.engine.Conn) ![]AliasRoutingPlan {
    const rows = try conn.query(a, comptime db.sql(
        \\SELECT CAST(key AS TEXT) AS key, alias, status, routing FROM api_models WHERE routing <> 'null' ORDER BY alias
    ), .{});
    defer db.freeRows(a, rows);

    var plans: AliasRoutingPlans = .empty;
    errdefer {
        for (plans.items) |plan| plan.deinit(a);
        plans.deinit(a);
    }

    for (rows) |row| {
        const routing_text = try row.getText("routing");
        // 计划比数据库行活得更久，解析字符串必须由计划的 arena 持有。
        const routing = std.json.parseFromSlice(?dto.ModelRouting, a, routing_text, .{ .allocate = .alloc_always }) catch return error.InvalidAliasRouting;
        var routing_owned = true;
        defer if (routing_owned) routing.deinit();
        if (routing.value == null) continue;

        const alias = try a.dupe(u8, try row.getText("alias"));
        errdefer a.free(alias);
        const key = try a.dupe(u8, try row.getText("key"));
        errdefer a.free(key);

        try plans.append(a, .{
            .key = key,
            .alias = alias,
            .status = try row.getInt("status"),
            .routing = routing,
        });
        routing_owned = false;
    }

    return plans.toOwnedSlice(a);
}

fn removeLegacyAliasUnits(a: Allocator, units: *std.ArrayListUnmanaged(RouteUnitRecord), aliases: *const AliasNames) void {
    var retained: usize = 0;
    for (units.items, 0..) |*unit, index| {
        if (aliases.contains(unit.public_model)) {
            unit.deinit(a);
            continue;
        }
        if (retained != index) units.items[retained] = unit.*;
        retained += 1;
    }
    units.items.len = retained;
}

fn indexChannels(a: Allocator, channels: []const ChannelRecord) Allocator.Error!ChannelIndex {
    var index: ChannelIndex = .empty;
    errdefer index.deinit(a);

    for (channels) |*channel| {
        try index.put(a, channel.meta.key, channel);
    }

    return index;
}

fn appendAliasRoutingUnits(
    a: Allocator,
    units: *std.ArrayListUnmanaged(RouteUnitRecord),
    channels: *const ChannelIndex,
    route_sources: *const ChannelRouteSources,
    plan: AliasRoutingPlan,
) !void {
    for (plan.routing.value.?.tiers) |tier| {
        for (tier.routes) |route_config| {
            const channel = channels.get(route_config.channel_key) orelse continue;
            const source = route_sources.getPtr(route_config.channel_key) orelse continue;
            if (!source.upstream_models.contains(route_config.upstream_model)) continue;

            try appendAliasRouteUnits(a, units, plan, channel, tier, route_config);
        }
    }
}

/// 把一条别名路由展开成路由单元，同时把层策略与层边界投影到单元上：
/// 数据面按 `layerStrategy` 选层规则、按 `priority`/`contextWindow` 排序与过滤、
/// 按 `selector` 选同层策略；缺了这三个字段，别名分层面板就只是装饰。
fn appendAliasRouteUnits(
    a: Allocator,
    units: *std.ArrayListUnmanaged(RouteUnitRecord),
    plan: AliasRoutingPlan,
    channel: *const ChannelRecord,
    tier: dto.ModelRouteTier,
    route_config: dto.ModelRoute,
) !void {
    const layer_strategy = @tagName(plan.routing.value.?.strategy);
    const selector = @tagName(tier.selector);

    for (channel.keys) |key| {
        var unit = RouteUnitRecord{
            .meta = .{
                .key = try std.fmt.allocPrint(a, "{s}/{s}/{d}/{s}", .{ plan.key, channel.meta.key, key.index, route_config.upstream_model }),
                .schema_version = route_schema_version,
                .logical_version = 0,
                .origin = "",
                .updated_at = .epoch,
            },
            .group = "",
            .public_model = "",
            .channel_key = "",
            .key_index = key.index,
            .upstream_model = "",
            .layer_strategy = "",
            .selector = null,
            .priority = @intCast(tier.priority),
            .context_window = tier.context_window,
            .weight = route_config.weight,
            .status = enabled_status,
        };
        errdefer unit.deinit(a);

        unit.meta.origin = try a.dupe(u8, origin);
        unit.group = try a.dupe(u8, gateway_core.gate.pricing_baseline_group);
        unit.public_model = try a.dupe(u8, plan.alias);
        unit.channel_key = try a.dupe(u8, channel.meta.key);
        unit.upstream_model = try a.dupe(u8, route_config.upstream_model);
        unit.layer_strategy = try a.dupe(u8, layer_strategy);
        unit.selector = try a.dupe(u8, selector);
        try units.append(a, unit);
    }
}

fn indexChannelModels(a: Allocator, models: []ParsedModel) Allocator.Error!ChannelRouteSource {
    var upstream_models: std.StringHashMapUnmanaged(void) = .empty;
    errdefer upstream_models.deinit(a);

    for (models) |model| try upstream_models.put(a, model.upstream, {});

    return .{ .models = models, .upstream_models = upstream_models };
}

fn deinitChannelRouteSource(a: Allocator, source: *ChannelRouteSource) void {
    source.upstream_models.deinit(a);
    freeModels(a, source.models);
}

fn deinitChannelRouteSources(a: Allocator, sources: *ChannelRouteSources) void {
    var iterator = sources.iterator();
    while (iterator.next()) |entry| deinitChannelRouteSource(a, entry.value_ptr);
    sources.deinit(a);
}

fn meta(a: Allocator, key: []const u8, version: u32) !gateway_core.SyncMeta {
    const key_copy = try a.dupe(u8, key);
    errdefer a.free(key_copy);

    return .{
        .key = key_copy,
        .schema_version = version,
        .logical_version = 0,
        .origin = try a.dupe(u8, origin),
        .updated_at = .epoch,
    };
}

/// 解析 JSON 字符串数组。非数组或畸形载荷返回空列表，而不是加载失败；
/// 返回值始终由分配器拥有。
fn parseStringList(a: Allocator, text: []const u8) ![]const []const u8 {
    if (text.len == 0) return a.alloc([]const u8, 0);

    var document = std.json.parseFromSlice(std.json.Value, a, text, .{}) catch
        return a.alloc([]const u8, 0);
    defer document.deinit();

    const array = switch (document.value) {
        .array => |items| items,
        else => return a.alloc([]const u8, 0),
    };

    const out = try a.alloc([]const u8, array.items.len);
    var filled: usize = 0;
    errdefer {
        for (out[0..filled]) |item| a.free(item);
        a.free(out);
    }
    for (array.items, 0..) |item, index| {
        out[index] = switch (item) {
            .string => |value| try a.dupe(u8, value),
            else => try a.dupe(u8, ""),
        };
        filled = index + 1;
    }
    return out;
}

fn freeStringList(a: Allocator, items: []const []const u8) void {
    for (items) |item| a.free(item);
    a.free(items);
}

/// 同一次解析同时供旧路由展开和别名可用模型索引使用。
const ParsedModel = struct {
    alias: []const u8,
    upstream: []const u8,
};

/// `channel.models` 接受裸别名或 `{alias, upstream}` 对象。
fn parseModels(a: Allocator, text: []const u8) ![]ParsedModel {
    if (text.len == 0) return a.alloc(ParsedModel, 0);

    var document = std.json.parseFromSlice(std.json.Value, a, text, .{}) catch
        return a.alloc(ParsedModel, 0);
    defer document.deinit();

    const array = switch (document.value) {
        .array => |items| items,
        else => return a.alloc(ParsedModel, 0),
    };

    var out: std.ArrayListUnmanaged(ParsedModel) = .empty;
    errdefer {
        for (out.items) |model| {
            a.free(model.alias);
            a.free(model.upstream);
        }
        out.deinit(a);
    }

    for (array.items) |item| {
        switch (item) {
            .string => |alias| try appendModel(a, &out, alias, alias),
            .object => |object| {
                const alias = switch (object.get("alias") orelse continue) {
                    .string => |value| value,
                    else => continue,
                };
                const upstream = switch (object.get("upstream") orelse .null) {
                    .string => |value| if (value.len == 0) alias else value,
                    else => alias,
                };
                try appendModel(a, &out, alias, upstream);
            },
            else => {},
        }
    }
    return out.toOwnedSlice(a);
}

/// 复制一对解析后的模型并原子追加：任一字符串复制失败都不会在列表里留下半对。
fn appendModel(
    a: Allocator,
    out: *std.ArrayListUnmanaged(ParsedModel),
    alias: []const u8,
    upstream: []const u8,
) !void {
    const alias_copy = try a.dupe(u8, alias);
    errdefer a.free(alias_copy);
    const upstream_copy = try a.dupe(u8, upstream);
    errdefer a.free(upstream_copy);
    try out.append(a, .{ .alias = alias_copy, .upstream = upstream_copy });
}

fn freeModels(a: Allocator, models: []ParsedModel) void {
    for (models) |model| {
        a.free(model.alias);
        a.free(model.upstream);
    }
    a.free(models);
}

/// `channel.keys` 是上游密钥的 JSON 数组；引擎记录需要稳定下标，
/// 因此数组位置即 key 下标。
fn parseChannelKeys(a: Allocator, text: []const u8) ![]gateway_core.records.ChannelKey {
    const secrets = try parseStringList(a, text);
    defer freeStringList(a, secrets);

    const out = try a.alloc(gateway_core.records.ChannelKey, secrets.len);
    var filled: usize = 0;
    errdefer {
        for (out[0..filled]) |key| key.deinit(a);
        a.free(out);
    }
    for (secrets, 0..) |secret, index| {
        out[index] = .{
            .index = @intCast(index),
            .secret = try a.dupe(u8, secret),
            .rpm_limit = 0,
        };
        filled = index + 1;
    }
    return out;
}

const ParsedSettings = struct {
    value: gateway_core.records.ChannelSettings = .initial,
    max_concurrency: ?u32 = null,
};

/// 把不透明的 `channel.settings` blob 提升为类型化记录。未知键由
/// `ChannelSettings.fromValue` 保留；畸形 blob 使用默认值，但存在合法
/// `max_concurrency` 时仍然保留。
fn parseSettings(a: Allocator, text: []const u8) !ParsedSettings {
    if (text.len == 0) return .{};

    var document = std.json.parseFromSlice(std.json.Value, a, text, .{}) catch return .{};
    defer document.deinit();

    const max_concurrency: ?u32 = switch (document.value) {
        .object => |object| blk: {
            const value = object.get("max_concurrency") orelse break :blk null;
            break :blk switch (value) {
                .integer => |count| @intCast(@max(0, count)),
                else => null,
            };
        },
        else => null,
    };

    return switch (try gateway_core.records.ChannelSettings.fromValue(a, document.value)) {
        .value => |settings| .{ .value = settings, .max_concurrency = max_concurrency },
        .failure => |failure| blk: {
            var owned = failure;
            owned.deinit(a);
            break :blk .{ .max_concurrency = max_concurrency };
        },
    };
}

test "目录模型匹配兼容旧字符串和无 upstream 的 alias 对象" {
    const a = std.testing.allocator;
    const text = "[\"gpt-legacy\",{\"alias\":\"gpt-alias\"},{\"alias\":\"gpt-null\",\"upstream\":null},{\"alias\":\"gpt-invalid-upstream\",\"upstream\":42},{\"alias\":\"gpt-empty-upstream\",\"upstream\":\"\"},{\"alias\":\"gpt-mapped\",\"upstream\":\"provider-model\"},{\"alias\":\"\",\"upstream\":\"empty-alias-upstream\"},{\"upstream\":\"orphan-upstream\"},{\"alias\":42,\"upstream\":\"invalid-alias-upstream\"},false]";
    const models = try parseModels(a, text);
    var source = indexChannelModels(a, models) catch |err| {
        freeModels(a, models);
        return err;
    };
    defer deinitChannelRouteSource(a, &source);

    try std.testing.expect(source.upstream_models.contains("gpt-legacy"));
    try std.testing.expect(source.upstream_models.contains("gpt-alias"));
    try std.testing.expect(source.upstream_models.contains("gpt-null"));
    try std.testing.expect(source.upstream_models.contains("gpt-invalid-upstream"));
    try std.testing.expect(source.upstream_models.contains("gpt-empty-upstream"));
    try std.testing.expect(source.upstream_models.contains("provider-model"));
    try std.testing.expect(source.upstream_models.contains("empty-alias-upstream"));
    try std.testing.expect(!source.upstream_models.contains("orphan-upstream"));
    try std.testing.expect(!source.upstream_models.contains("invalid-alias-upstream"));
    try std.testing.expect(!source.upstream_models.contains("missing-model"));
}

fn testInsertChannel(store: *@import("db_runtime").Runtime, name: []const u8, channel_type: []const u8, base_url: []const u8, keys: []const u8, models: []const u8, weight: i32, status: i16) !i64 {
    const rows = try store.query(std.testing.allocator, comptime db.sql(
        \\INSERT INTO channel (name, channel_type, base_url, keys, models, weight, status, created_at, updated_at)
        \\VALUES (?, ?, ?, ?, ?, ?, ?, {now}, {now})
        \\RETURNING CAST(key AS INTEGER) AS id
    ), .{ name, channel_type, base_url, keys, models, weight, status });
    defer db.freeRows(std.testing.allocator, rows);
    return rows[0].getInt("id");
}

test "目录加载：渠道展开单位为路由单元、禁用渠道跳过、价格为通配分组内部单位" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    _ = try testInsertChannel(&store, "Primary", "openai-responses", "https://up.example/v1", "[\"sk-a\",\"sk-b\"]", "[{\"alias\":\"gpt-public\",\"upstream\":\"gpt-real\"},\"plain-model\"]", 5, 1);
    _ = try testInsertChannel(&store, "Disabled", "openai", "https://off.example/v1", "[\"sk-x\"]", "[\"gpt-public\"]", 9, 0);

    _ = try store.exec(comptime db.sql(
        \\INSERT INTO model_prices (model, input, output, cache) VALUES (?, ?, ?, ?)
    ), .{ "gpt-real", @as(f64, 2.5), @as(f64, 10.0), @as(f64, 0.5) });

    var leased = try store.acquireRequest();
    defer leased.releaseRequest();
    var wire = try load(a, &leased.conn.?);
    defer wire.deinit(a);

    try std.testing.expectEqual(@as(usize, 1), wire.channels.len);
    try std.testing.expectEqualStrings("Primary", wire.channels[0].name);
    try std.testing.expectEqualStrings("openai-responses", wire.channels[0].provider_type);
    try std.testing.expectEqual(@as(usize, 2), wire.channels[0].keys.len);
    // 1 个渠道 × 2 个 key × 2 个模型 = 4 个路由单元。
    try std.testing.expectEqual(@as(usize, 4), wire.units.len);
    for (wire.units) |unit| {
        try std.testing.expectEqualStrings("default", unit.group);
        try std.testing.expectEqual(@as(i64, 1), unit.status);
        try std.testing.expectEqual(@as(u32, 5), unit.weight);
        try std.testing.expectEqual(@as(u32, 5), unit.meta.schema_version);
        try std.testing.expect(std.mem.eql(u8, unit.layer_strategy, ""));
    }
    // 两个 key 下标都展开。
    var key_indexes = [_]bool{ false, false };
    for (wire.units) |unit| key_indexes[unit.key_index] = true;
    try std.testing.expect(key_indexes[0] and key_indexes[1]);

    try std.testing.expectEqual(@as(usize, 1), wire.prices.len);
    try std.testing.expectEqualStrings("gpt-real", wire.prices[0].model);
    try std.testing.expectEqualStrings("", wire.prices[0].group);
    // $2.5/M × 500_000 = 1_250_000 内部单位/M
    try std.testing.expectApproxEqAbs(@as(f64, 2.5 * gateway_core.gate.internal_units_per_dollar), wire.prices[0].input_per_m, 1e-3);
    try std.testing.expectApproxEqAbs(@as(f64, 10.0 * gateway_core.gate.internal_units_per_dollar), wire.prices[0].output_per_m, 1e-3);
    try std.testing.expectApproxEqAbs(@as(f64, 0.5 * gateway_core.gate.internal_units_per_dollar), wire.prices[0].cache_per_m, 1e-3);
}

test "目录加载：别名路由替换渠道默认单元并投影分层策略" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    const channel_id = try testInsertChannel(&store, "Primary", "openai", "https://up.example/v1", "[\"sk-a\"]", "[{\"alias\":\"gpt-public\",\"upstream\":\"gpt-real\"}]", 1, 1);
    const channel_key = try std.fmt.allocPrint(a, "{d}", .{channel_id});

    const routing =
        \\{"strategy":"priority","tiers":[
        \\ {"id":"primary","priority":10,"context_window":0,"selector":"round_robin","routes":[{"channel_key":"CH","upstream_model":"gpt-real","weight":3}]},
        \\ {"id":"fallback","priority":1,"context_window":0,"selector":"p2c","routes":[]}
        \\ ]}
    ;
    const routing_json = try std.mem.replaceOwned(u8, a, routing, "CH", channel_key);
    _ = try store.exec(comptime db.sql(
        \\INSERT INTO api_models (alias, upstream, status, routing, created_at, updated_at)
        \\VALUES (?, ?, ?, ?, {now}, {now})
    ), .{ "gpt-public", "gpt-real", @as(i64, 1), routing_json });

    var leased = try store.acquireRequest();
    defer leased.releaseRequest();
    var wire = try load(a, &leased.conn.?);
    defer wire.deinit(a);

    // 原渠道默认单元被别名路由替换，只剩一条带分层的单元。
    try std.testing.expectEqual(@as(usize, 1), wire.units.len);
    const unit = wire.units[0];
    try std.testing.expectEqualStrings("gpt-public", unit.public_model);
    try std.testing.expectEqualStrings("gpt-real", unit.upstream_model);
    try std.testing.expectEqualStrings("priority", unit.layer_strategy);
    try std.testing.expectEqualStrings("round_robin", unit.selector.?);
    try std.testing.expectEqual(@as(i64, 10), unit.priority);
    try std.testing.expectEqual(@as(u32, 3), unit.weight);
    try std.testing.expectEqual(@as(u32, 5), unit.meta.schema_version);
}
