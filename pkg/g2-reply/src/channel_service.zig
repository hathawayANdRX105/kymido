//! 上游渠道的完整持久化与掩码读取投影。
const std = @import("std");
const route = @import("route");
const dto = @import("dto");
const db = @import("db");
const upstream_probe = @import("upstream_probe.zig");
const values = @import("helper");
const db_rows = @import("db_row_values");

const Runtime = @import("db_runtime").Runtime;

// ── 本域路由与处理入口（与业务、查询同文件） ─────────────────────

/// 管理面渠道路由。
pub const routes = [_]route.Route{
    .{ .method = .get, .path = "/api/channel", .handler = handleListChannels, .meta = route.access.admin },
    .{ .method = .get, .path = "/api/channel/:key", .handler = handleGetChannel, .meta = route.access.admin },
    .{ .method = .post, .path = "/api/channel", .handler = handleCreateChannel, .meta = route.access.admin },
    .{ .method = .put, .path = "/api/channel/:key", .handler = handleUpdateChannel, .meta = route.access.admin },
    .{ .method = .delete, .path = "/api/channel/:key", .handler = handleDeleteChannel, .meta = route.access.admin },
    .{ .method = .post, .path = "/api/channel/fetch_models", .handler = handleFetchChannelModels, .meta = route.access.admin },
};

fn handleListChannels(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const pq = try pageQuery(a, req, db.page_size_default);
    const page = try listPage(a, st, pq.page, pq.size);
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, page) };
}

fn handleGetChannel(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    if (key.len == 0) return try notFound(a, "channel not found");
    const channel_view = (try get(a, st, key)) orelse
        return try notFound(a, "channel not found");
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, channel_view) };
}

fn handleCreateChannel(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    if (req.body.len == 0) return try badRequest(a, "empty body");
    const parsed = std.json.parseFromSliceLeaky(
        dto.ChannelCreateRequest,
        a,
        req.body,
        .{},
    ) catch
        return try badRequest(a, "invalid JSON body");
    const channel_view = create(a, st, parsed) catch |e| switch (e) {
        error.NameRequired => return try badRequest(a, "name required"),
        error.BaseUrlRequired => return try badRequest(a, "base_url required"),
        error.EmptyKey => return try badRequest(a, "keys must not contain empty entries"),
        error.BadModels => return try badRequest(a, "models must be an array"),
        error.ChannelTypeRequired => return try badRequest(a, "channel_type required"),
        else => return e,
    };
    return .{ .status = 201, .content_type = "application/json", .body = try jsonify(a, channel_view) };
}

fn handleUpdateChannel(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const parsed = std.json.parseFromSliceLeaky(
        dto.ChannelUpdateRequest,
        a,
        req.body,
        .{},
    ) catch return try badRequest(a, "invalid JSON body");
    const channel_view = update(a, st, key, parsed) catch |e| switch (e) {
        error.NotFound => return try notFound(a, "channel not found"),
        error.NameRequired => return try badRequest(a, "name required"),
        error.BaseUrlRequired => return try badRequest(a, "base_url required"),
        error.EmptyKey => return try badRequest(a, "keys must not contain empty entries"),
        error.BadModels => return try badRequest(a, "models must be an array"),
        else => return e,
    };
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, channel_view) };
}

fn handleFetchChannelModels(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    if (req.body.len == 0) return try badRequest(a, "empty body");
    const parsed = std.json.parseFromSliceLeaky(FetchModelsBody, a, req.body, .{}) catch
        return try badRequest(a, "invalid JSON body");
    var channel_type = parsed.channel_type orelse "openai";
    var base_url = parsed.base_url orelse "";
    var api_key = parsed.api_key orelse "";
    var settings = parsed.settings orelse .null;
    if (parsed.channel_key) |ck| {
        if (ck.len > 0) {
            const creds = (try getProbeCredentials(a, st, ck)) orelse
                return try notFound(a, "channel not found");
            if (parsed.channel_type == null) channel_type = creds.channel_type;
            if (base_url.len == 0) base_url = creds.base_url;
            if (api_key.len == 0) api_key = creds.first_key;
            if (parsed.settings == null) settings = creds.settings;
        }
    }
    if (base_url.len == 0) return try badRequest(a, "base_url required");
    const custom_headers = try upstream_probe.headersFromSettings(a, settings);
    st.releaseRequest();
    const fetched = upstream_probe.fetchModels(a, st.io, channel_type, base_url, api_key, custom_headers) catch |e| switch (e) {
        error.UpstreamBadResponse => return try envelope(a, .upstream_error, "invalid upstream models response"),
        else => return try envelope(a, .upstream_error, "failed to reach upstream"),
    };
    if (fetched.http_status) |status| {
        return try envelope(a, .upstream_error, try std.fmt.allocPrint(a, "upstream HTTP {d}", .{status}));
    }
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, .{ .models = fetched.models }) };
}

fn handleDeleteChannel(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const removed = try remove(st, key);
    if (!removed) return try notFound(a, "channel not found");
    return .{ .status = 204, .content_type = null, .body = "" };
}

const jsonify = route.jsonify;
const notFound = route.notFound;
const badRequest = route.badRequest;
const pageQuery = route.pageQuery;
const envelope = route.errorResponse;

const FetchModelsBody = struct {
    channel_key: ?[]const u8 = null,
    channel_type: ?[]const u8 = null,
    base_url: ?[]const u8 = null,
    api_key: ?[]const u8 = null,
    settings: ?std.json.Value = null,
};

pub fn listPage(a: std.mem.Allocator, store: *Runtime, page: usize, size: usize) !dto.ChannelPage {
    const page_no = db.normalizePage(page);
    const limit_size = db.clampPageSize(size);

    // 分页读取渠道列表，按创建时间和 key 升序排列。
    const channel_list = comptime db.sql(
        \\SELECT CAST(key AS TEXT) AS key, name, channel_type, base_url, keys, models, groups, weight, status,
        \\       tags, settings, test_model, remark, created_at, updated_at
        \\FROM channel
        \\ORDER BY created_at, key
        \\LIMIT ? OFFSET ?
    );

    const totals = try store.query(a, comptime db.sql("SELECT COUNT(*) AS n FROM channel"), .{});
    const rows = try store.query(a, channel_list, .{
        @as(i64, @intCast(limit_size)), db.pageOffset(page_no, limit_size),
    });

    const views = try a.alloc(dto.ChannelView, rows.len);

    for (rows, views) |row, *v| v.* = try view(a, try rowView(a, row));

    return .{
        .items = views,
        .total = @intCast(try totals[0].getInt("n")),
        .page = page_no,
        .size = limit_size,
    };
}

pub fn get(a: std.mem.Allocator, store: *Runtime, key: []const u8) !?dto.ChannelView {
    // 按 key 读取渠道当前行，供详情和更新合并字段使用。
    const channel_get = comptime db.sql(
        \\SELECT CAST(key AS TEXT) AS key, name, channel_type, base_url, keys, models, groups, weight, status,
        \\       tags, settings, test_model, remark, created_at, updated_at
        \\FROM channel
        \\WHERE key = ?
    );

    const rows = try store.query(a, channel_get, .{key});

    if (rows.len == 0) return null;

    return try view(a, try rowView(a, rows[0]));
}

pub fn create(a: std.mem.Allocator, store: *Runtime, req: dto.ChannelCreateRequest) !dto.ChannelView {
    if (req.name.len == 0) return error.NameRequired;
    if (req.channel_type.len == 0) return error.ChannelTypeRequired;
    if (req.base_url.len == 0) return error.BaseUrlRequired;

    const keys = req.keys orelse &.{};
    try validateKeys(keys);

    const models = req.models orelse std.json.Value{ .array = std.array_list.Managed(std.json.Value).init(a) };
    try validateModels(models);

    const keys_json = try values.jsonText(a, .{ .array = try stringsJsonArray(a, keys) });
    const models_json = try values.jsonText(a, models);
    const groups_json = "[]";
    const tags_json = try values.jsonText(a, req.tags);
    const settings_json = try values.jsonText(a, req.settings);

    // 创建渠道，保存 keys、models、groups、tags 和 settings JSON；key 由自增主键生成。
    const channel_insert = comptime db.sql(
        \\INSERT INTO channel
        \\    (name, channel_type, base_url, keys, models, groups, weight, status, tags, settings, test_model, remark, created_at, updated_at)
        \\VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {now}, {now})
        \\RETURNING CAST(key AS TEXT) AS key
    );

    const inserted = try store.query(a, channel_insert, .{
        req.name,    req.channel_type, req.base_url,  keys_json,      models_json, groups_json,
        @as(i64, 1), @as(i64, 1),      tags_json,        settings_json, req.test_model, req.remark,
    });
    const key = try a.dupe(u8, try inserted[0].getText("key"));

    return (try get(a, store, key)).?;
}

/// 更新所有可写字段。省略的字段保留当前值；
/// 可空字段和数组可用 JSON null 显式清空。
pub fn update(a: std.mem.Allocator, store: *Runtime, key: []const u8, req: dto.ChannelUpdateRequest) !dto.ChannelView {
    const current = (try getRow(a, store, key)) orelse return error.NotFound;
    const name = req.name.resolve(current.name);
    const channel_type = req.channel_type.resolve(current.channel_type);
    const base_url = req.base_url.resolve(current.base_url);
    const remark = req.remark.resolve(current.remark);
    const test_model = req.test_model.resolveNullable(current.test_model);
    const keys = switch (req.keys.inner) {
        .set => |items| items,
        .clear => &.{},
        .missing => current.keys,
    };
    const models = switch (req.models.inner) {
        .set => |value| value,
        .clear => .null,
        .missing => current.models,
    };
    const tags = switch (req.tags.inner) {
        .set => |value| value,
        .clear => .null,
        .missing => current.tags,
    };
    const settings = switch (req.settings.inner) {
        .set => |value| value,
        .clear => .null,
        .missing => current.settings,
    };
    if (name.len == 0) return error.NameRequired;
    if (channel_type.len == 0) return error.ChannelTypeRequired;
    if (base_url.len == 0) return error.BaseUrlRequired;
    try validateKeys(keys);
    try validateModels(models);

    // 写入更新后的渠道字段。
    const update_sql = comptime db.sql(
        \\UPDATE channel SET name = ?, channel_type = ?, base_url = ?, keys = ?, models = ?,
        \\ groups = ?, weight = ?, status = ?, tags = ?, settings = ?, test_model = ?, remark = ?, updated_at = {now}
        \\WHERE key = ?
    );

    _ = try store.exec(update_sql, .{
        name,                                                                channel_type,                   base_url,
        try values.jsonText(a, .{ .array = try stringsJsonArray(a, keys) }), try values.jsonText(a, models), try values.jsonText(a, .{ .array = try stringsJsonArray(a, current.groups) }),
        current.weight,                                                      @as(i64, current.status),       try values.jsonText(a, tags),
        try values.jsonText(a, settings),                                    test_model,                     remark,
        key,
    });

    return (try get(a, store, key)).?;
}

pub fn remove(store: *Runtime, key: []const u8) !bool {
    // 按 key 删除渠道。
    return (try store.exec(comptime db.sql("DELETE FROM channel WHERE key = ?"), .{key})) > 0;
}

fn getRow(a: std.mem.Allocator, store: *Runtime, key: []const u8) !?ChannelRow {

    // 按 key 读取渠道当前行，供详情和更新合并字段使用。
    const channel_get = comptime db.sql(
        \\SELECT CAST(key AS TEXT) AS key, name, channel_type, base_url, keys, models, groups, weight, status,
        \\       tags, settings, test_model, remark, created_at, updated_at
        \\FROM channel
        \\WHERE key = ?
    );
    const rows = try store.query(a, channel_get, .{key});
    if (rows.len == 0) return null;
    return try rowView(a, rows[0]);
}
pub const ProbeCredentials = struct {
    channel_type: []const u8,
    base_url: []const u8,
    first_key: []const u8,
    test_model: ?[]const u8,
    settings: std.json.Value,
    models: std.json.Value,
};

pub fn getProbeCredentials(a: std.mem.Allocator, store: *Runtime, key: []const u8) !?ProbeCredentials {
    const row = (try getRow(a, store, key)) orelse return null;
    return .{
        .channel_type = row.channel_type,
        .base_url = row.base_url,
        .first_key = if (row.keys.len > 0) row.keys[0] else "",
        .test_model = row.test_model,
        .settings = row.settings,
        .models = row.models,
    };
}

fn view(a: std.mem.Allocator, row: ChannelRow) !dto.ChannelView {
    const masked: ?[]const []const u8 = if (row.keys.len == 0) null else blk: {
        const out = try a.alloc([]const u8, row.keys.len);
        for (row.keys, out) |secret, *mask| mask.* = try values.maskSecret(a, secret);
        break :blk out;
    };
    return .{
        .key = row.key,
        .name = row.name,
        .channel_type = row.channel_type,
        .base_url = row.base_url,
        .key_count = @intCast(row.keys.len),
        .keys = masked,
        .models = row.models,
        .groups = row.groups,
        .weight = row.weight,
        .status = row.status,
        .tags = row.tags,
        .settings = row.settings,
        .test_model = row.test_model,
        .remark = row.remark,
        .created_at = row.created_at,
        .updated_at = row.updated_at,
    };
}

const ChannelRow = struct {
    key: []const u8,
    name: []const u8,
    channel_type: []const u8,
    base_url: []const u8,
    keys: []const []const u8,
    models: std.json.Value,
    groups: []const []const u8,
    weight: i32,
    status: i16,
    tags: std.json.Value,
    settings: std.json.Value,
    test_model: ?[]const u8,
    remark: []const u8,
    created_at: []const u8,
    updated_at: []const u8,
};

fn rowView(a: std.mem.Allocator, r: db.Row) !ChannelRow {
    return .{
        .key = try r.getText("key"),
        .name = try r.getText("name"),
        .channel_type = try r.getText("channel_type"),
        .base_url = try r.getText("base_url"),
        .keys = try values.stringArray(a, try r.getText("keys")),
        .models = try values.parseJson(a, try r.getText("models")),
        .groups = try values.stringArray(a, try r.getText("groups")),
        .weight = @intCast(try r.getInt("weight")),
        .status = @intCast(try r.getInt("status")),
        .tags = try values.parseJson(a, try r.getText("tags")),
        .settings = try values.parseJson(a, try r.getText("settings")),
        .test_model = try db_rows.nullableText(r, "test_model"),
        .remark = try r.getText("remark"),
        .created_at = try r.getText("created_at"),
        .updated_at = try r.getText("updated_at"),
    };
}

fn validateKeys(keys: []const []const u8) !void {
    for (keys) |key| if (key.len == 0) return error.EmptyKey;
}

fn validateModels(models: std.json.Value) !void {
    switch (models) {
        .null, .array => {},
        else => return error.BadModels,
    }
}

fn stringsJsonArray(a: std.mem.Allocator, strings: []const []const u8) !std.json.Array {
    var out = std.json.Array.init(a);
    try out.ensureTotalCapacity(strings.len);
    for (strings) |text| out.appendAssumeCapacity(.{ .string = text });
    return out;
}

test "完整渠道字段往返且密钥保持掩码" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    const models = try values.parseJson(a, "[{\"alias\":\"gpt-public\",\"upstream\":\"gpt-real\"}]");
    const settings = try values.parseJson(a, "{\"timeout\":30,\"headers\":{\"X-Test\":\"yes\"}}");
    const tags = try values.parseJson(a, "[\"prod\"]");
    const created = try create(a, &store, .{
        .name = "完整渠道",
        .channel_type = "anthropic",
        .base_url = "https://provider.example/v1",
        .keys = &.{"sk-very-secret-provider-key"},
        .models = models,
        .test_model = "claude-real",
        .remark = "kept",
        .tags = tags,
        .settings = settings,
    });
    try std.testing.expectEqual(@as(u32, 1), created.key_count);
    try std.testing.expect(created.keys.?[0].len > 0);
    try std.testing.expect(std.mem.indexOf(u8, created.keys.?[0], "very-secret") == null);
    try std.testing.expectEqualStrings("anthropic", created.channel_type);
    try std.testing.expectEqualStrings("claude-real", created.test_model.?);

    const fetched = (try get(a, &store, created.key)).?;
    try std.testing.expectEqualStrings("gpt-public", fetched.models.?.array.items[0].object.get("alias").?.string);
    try std.testing.expectEqual(@as(i64, 30), fetched.settings.object.get("timeout").?.integer);
    try std.testing.expectEqualStrings("kept", fetched.remark);

    const updated = try update(a, &store, created.key, .{
        .name = dto.Patch([]const u8).set("renamed"),
        .keys = dto.Patch([]const []const u8).set(&.{"second-secret-key"}),
        .test_model = dto.Patch([]const u8).clear(),
        .settings = dto.Patch(std.json.Value).set(try values.parseJson(a, "{\"timeout\":60}")),
    });
    try std.testing.expectEqualStrings("renamed", updated.name);
    try std.testing.expectEqualStrings("anthropic", updated.channel_type);
    try std.testing.expectEqualStrings("https://provider.example/v1", updated.base_url);
    try std.testing.expect(updated.test_model == null);
    try std.testing.expectEqualStrings("gpt-real", updated.models.?.array.items[0].object.get("upstream").?.string);
    try std.testing.expectEqual(@as(i64, 60), updated.settings.object.get("timeout").?.integer);
    try std.testing.expectEqual(@as(u32, 1), updated.key_count);
    try std.testing.expect(std.mem.indexOf(u8, updated.keys.?[0], "second-secret") == null);

    const page = try listPage(a, &store, 1, 20);
    try std.testing.expectEqual(@as(u32, 1), page.items[0].key_count);
    try std.testing.expectEqualStrings("renamed", page.items[0].name);
}

test "渠道往返保留默认值并拒绝非法状态" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();
    const v = try create(a, &store, .{ .name = "main", .base_url = "https://api.example.com" });
    try std.testing.expectEqual(@as(u32, 0), v.key_count);
    try std.testing.expect(v.keys == null);
    try std.testing.expectEqual(@as(i16, 1), v.status);
    const updated = try update(a, &store, v.key, .{ .name = dto.Patch([]const u8).set("main-2") });
    try std.testing.expectEqualStrings("main-2", updated.name);
    try std.testing.expectError(error.NotFound, update(a, &store, "missing", .{}));
    try std.testing.expect(try remove(&store, v.key));
    try std.testing.expect(!try remove(&store, v.key));
}

test "渠道列表分页不重叠" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();
    for (0..5) |i| _ = try create(a, &store, .{
        .name = try std.fmt.allocPrint(a, "ch-{d}", .{i}),
        .base_url = "https://api.example.com",
    });
    const p1 = try listPage(a, &store, 1, 2);
    const p2 = try listPage(a, &store, 2, 2);
    const p3 = try listPage(a, &store, 3, 2);
    try std.testing.expectEqual(@as(usize, 5), p1.total);
    try std.testing.expectEqual(@as(usize, 1), p3.items.len);
    var seen = std.StringHashMap(void).init(a);
    for ([_]*const dto.ChannelPage{ &p1, &p2, &p3 }) |page| for (page.items) |item| {
        try std.testing.expect(!seen.contains(item.key));
        try seen.put(item.key, {});
    };
    try std.testing.expectEqual(@as(usize, 5), seen.count());
}
