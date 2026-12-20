//! 通用配置预设域 —— 可复用的文本与结构化配置预设。
//!
//! 覆盖端点：
//!   * GET    /api/presets?kind=      —— 预设列表（可按种类过滤）
//!   * POST   /api/presets            —— 创建
//!   * PUT    /api/presets/:key       —— 更新
//!   * DELETE /api/presets/:key       —— 删除
//!
//! 预设按 kind 归类，format 只描述负载形态（text / headers / json / options）。
//! 服务端不认识具体业务种类，也不 import 任何业务域。
//!
//! 层规则：presets -> core, dto, db。不 import http 与 main。

const std = @import("std");
const dto = @import("dto.zig");
const route = @import("route");
const db = @import("db");

const Runtime = @import("db_runtime").Runtime;

// ── 本域路由与处理入口 ─────────────────────────────────────────────

/// 通用预设路由。
pub const routes = [_]route.Route{
    .{ .method = .get, .path = "/api/presets", .handler = handleListPresets, .meta = route.access.admin },
    .{ .method = .post, .path = "/api/presets", .handler = handleCreatePreset, .meta = route.access.admin },
    .{ .method = .put, .path = "/api/presets/:key", .handler = handleUpdatePreset, .meta = route.access.admin },
    .{ .method = .delete, .path = "/api/presets/:key", .handler = handleDeletePreset, .meta = route.access.admin },
};

fn handleListPresets(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const pq = try pageQuery(a, req, db.page_size_default);
    const kind = (try queryParam(a, req.query, "kind")) orelse "";
    const page = try listPage(a, st, kind, pq.page, pq.size);
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, page) };
}

fn handleCreatePreset(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const parsed = std.json.parseFromSliceLeaky(PresetBody, a, req.body, .{}) catch
        return try badRequest(a, "invalid JSON body");
    const view = create(a, st, parsed.kind, parsed.name, parsed.body orelse "", parsed.format orelse "text") catch |e| switch (e) {
        error.NameTaken => return try envelope(a, .conflict, "preset name already taken"),
        error.BadPresetKind => return try badRequest(a, "preset kind must be 1-64 chars"),
        error.BadPresetName => return try badRequest(a, "preset name must be 1-128 chars"),
        error.BadPresetFormat => return try badRequest(a, "preset format must be text, headers, json or options"),
        error.BadPresetBody => return try badRequest(a, "preset body is invalid for its format"),
        else => return e,
    };
    return .{ .status = 201, .content_type = "application/json", .body = try jsonify(a, view) };
}

fn handleUpdatePreset(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const parsed = std.json.parseFromSliceLeaky(PresetUpdateBody, a, req.body, .{}) catch
        return try badRequest(a, "invalid JSON body");
    const view = update(a, st, key, parsed.name, parsed.body, parsed.format) catch |e| switch (e) {
        error.NotFound => return try notFound(a, "preset not found"),
        error.NameTaken => return try envelope(a, .conflict, "preset name already taken"),
        error.BadPresetKind => return try badRequest(a, "preset kind must be 1-64 chars"),
        error.BadPresetName => return try badRequest(a, "preset name must be 1-128 chars"),
        error.BadPresetFormat => return try badRequest(a, "preset format must be text, headers, json or options"),
        error.BadPresetBody => return try badRequest(a, "preset body is invalid for its format"),
        else => return e,
    };
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, view) };
}

fn handleDeletePreset(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const removed = try remove(st, key);
    if (!removed) return try notFound(a, "preset not found");
    return .{ .status = 204, .content_type = null, .body = "" };
}

const jsonify = route.jsonify;
const notFound = route.notFound;
const badRequest = route.badRequest;
const pageQuery = route.pageQuery;
const queryParam = route.queryParam;
const envelope = route.errorResponse;

const PresetBody = struct {
    kind: []const u8,
    name: []const u8,
    body: ?[]const u8 = null,
    format: ?[]const u8 = null,
};

const PresetUpdateBody = struct {
    name: ?[]const u8 = null,
    body: ?[]const u8 = null,
    format: ?[]const u8 = null,
};

fn viewFromRow(row: db.Row) !dto.PresetView {
    return .{
        .key = try row.getText("key"),
        .kind = try row.getText("kind"),
        .name = try row.getText("name"),
        .body = try row.getText("body"),
        .format = try row.getText("format"),
        .created_at = try row.getText("created_at"),
        .updated_at = try row.getText("updated_at"),
    };
}

/// 分页列出预设；kind 为空时列出全部种类。
pub fn listPage(a: std.mem.Allocator, store: *Runtime, kind: []const u8, page: usize, size: usize) !dto.PresetPage {
    const page_no = db.normalizePage(page);
    const limit_size = db.clampPageSize(size);
    const filter_by_kind = kind.len > 0;

    const totals = if (filter_by_kind)
        try store.query(a, comptime db.sql("SELECT COUNT(*) AS n FROM presets WHERE kind = ?"), .{kind})
    else
        try store.query(a, comptime db.sql("SELECT COUNT(*) AS n FROM presets"), .{});
    const total: usize = @intCast(try totals[0].getInt("n"));

    const rows = if (filter_by_kind)
        try store.query(a, comptime db.sql(
            \\SELECT CAST(key AS TEXT) AS key, kind, name, body, format, created_at, updated_at FROM presets
            \\WHERE kind = ?
            \\ORDER BY created_at, key LIMIT ? OFFSET ?
        ), .{ kind, @as(i64, @intCast(limit_size)), db.pageOffset(page_no, limit_size) })
    else
        try store.query(a, comptime db.sql(
            \\SELECT CAST(key AS TEXT) AS key, kind, name, body, format, created_at, updated_at FROM presets
            \\ORDER BY created_at, key LIMIT ? OFFSET ?
        ), .{ @as(i64, @intCast(limit_size)), db.pageOffset(page_no, limit_size) });

    // 不释放：视图借用行文本，请求 arena 统一回收。
    const views = try a.alloc(dto.PresetView, rows.len);
    for (rows, views) |row, *v| {
        v.* = try viewFromRow(row);
    }

    return .{ .items = views, .total = total, .page = page_no, .size = limit_size };
}

/// 读取单个预设；不存在返回 null。
pub fn get(a: std.mem.Allocator, store: *Runtime, key: []const u8) !?dto.PresetView {
    const rows = try store.query(a, comptime db.sql(
        \\SELECT CAST(key AS TEXT) AS key, kind, name, body, format, created_at, updated_at FROM presets WHERE key = ?
    ), .{key});
    if (rows.len == 0) return null;
    return try viewFromRow(rows[0]);
}

fn kindNameTaken(a: std.mem.Allocator, store: *Runtime, kind: []const u8, name: []const u8, except_key: []const u8) !bool {
    const rows = try store.query(a, comptime db.sql(
        \\SELECT CAST(key AS TEXT) AS key FROM presets WHERE kind = ? AND name = ?
    ), .{ kind, name });
    for (rows) |row| {
        const key = try row.getText("key");
        if (except_key.len == 0 or !std.mem.eql(u8, key, except_key)) return true;
    }
    return false;
}

/// 创建预设；同一 kind 内 name 唯一。
pub fn create(a: std.mem.Allocator, store: *Runtime, kind: []const u8, name: []const u8, body: []const u8, format: []const u8) !dto.PresetView {
    try validatePreset(a, kind, name, body, format);
    if (try kindNameTaken(a, store, kind, name, "")) return error.NameTaken;

    const preset_insert = comptime db.sql(
        \\INSERT INTO presets (kind, name, body, format, created_at, updated_at)
        \\VALUES (?, ?, ?, ?, {now}, {now})
        \\RETURNING CAST(key AS TEXT) AS key
    );
    const inserted = store.query(a, preset_insert, .{ kind, name, body, format }) catch |e| {
        if (e == error.DbExecFailed) return error.NameTaken;
        return e;
    };
    const key = try a.dupe(u8, try inserted[0].getText("key"));
    return (try get(a, store, key)).?;
}

/// 更新预设；kind 创建后固定，null 参数保持原值。
pub fn update(a: std.mem.Allocator, store: *Runtime, key: []const u8, name: ?[]const u8, body: ?[]const u8, format: ?[]const u8) !dto.PresetView {
    const current = (try get(a, store, key)) orelse return error.NotFound;
    const next_name = name orelse current.name;
    const next_body = body orelse current.body;
    const next_format = format orelse current.format;
    try validatePreset(a, current.kind, next_name, next_body, next_format);

    if (!std.mem.eql(u8, next_name, current.name)) {
        if (try kindNameTaken(a, store, current.kind, next_name, key)) return error.NameTaken;
    }

    _ = store.exec(comptime db.sql(
        \\UPDATE presets SET name = ?, body = ?, format = ?, updated_at = {now} WHERE key = ?
    ), .{ next_name, next_body, next_format, key }) catch |e| switch (e) {
        error.DbExecFailed => return error.UpdateFailed,
        else => return error.UpdateFailed,
    };

    return (try get(a, store, key)).?;
}

/// 删除预设；返回是否真的删除了一行。
pub fn remove(store: *Runtime, key: []const u8) !bool {
    const affected = try store.exec(
        comptime db.sql("DELETE FROM presets WHERE key = ?"),
        .{key},
    );
    return affected > 0;
}

fn validatePreset(a: std.mem.Allocator, kind: []const u8, name: []const u8, body: []const u8, format: []const u8) !void {
    if (kind.len == 0 or kind.len > 64) return error.BadPresetKind;
    if (name.len == 0 or name.len > 128) return error.BadPresetName;
    if (body.len > 262144) return error.BadPresetBody;

    if (std.mem.eql(u8, format, "text")) {
        return;
    }
    if (std.mem.eql(u8, format, "headers")) {
        return validateHeaders(a, body);
    }
    if (std.mem.eql(u8, format, "json") or std.mem.eql(u8, format, "options")) {
        const parsed = std.json.parseFromSliceLeaky(std.json.Value, a, body, .{}) catch return error.BadPresetBody;
        _ = parsed;
        return;
    }
    return error.BadPresetFormat;
}

fn validateHeaders(a: std.mem.Allocator, headers_json: []const u8) !void {
    const parsed = std.json.parseFromSliceLeaky(std.json.Value, a, headers_json, .{}) catch return error.BadPresetBody;
    if (parsed != .object) return error.BadPresetBody;
    // HTTP 头值只能是字符串，数字或嵌套结构在发送时无法原样成为报文。
    for (parsed.object.values()) |value| {
        if (value != .string) return error.BadPresetBody;
    }
}

test "通用预设 CRUD 与 kind 过滤" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    const first = try create(a, &store, "aliases.description", "别名描述", "你好", "text");
    try std.testing.expectEqualStrings("你好", first.body);
    try std.testing.expectEqualStrings("aliases.description", first.kind);

    _ = try create(a, &store, "channels.headers", "请求头", "{\"X-Test\":\"1\"}", "headers");

    const page = try listPage(a, &store, "aliases.description", 1, 20);
    const total_i64: i64 = @intCast(page.total);
    try std.testing.expectEqual(@as(i64, 1), total_i64);
    try std.testing.expectEqualStrings("别名描述", page.items[0].name);

    const updated = try update(a, &store, first.key, "改名", null, null);
    try std.testing.expectEqualStrings("改名", updated.name);

    const removed = try remove(&store, first.key);
    try std.testing.expect(removed);

    // 同 kind 内重名冲突必须被拒。
    const again = create(a, &store, "channels.headers", "请求头", "{}", "headers");
    _ = again catch |e| {
        try std.testing.expectEqualStrings("NameTaken", @errorName(e));
        return;
    };
}
