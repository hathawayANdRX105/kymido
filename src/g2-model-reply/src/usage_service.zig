//! 用量统计：从本地 `usage_logs` 聚合出前端要的形状。
//!
//! 数据来源是网关结算事件（`recordGatewayEvent` 由内嵌网关的结算 sink 直接写入）。
//! 不依赖 user / billing 表：用户维度就是事件里的 `user_key` 字符串。
//!
//! 路由：
//!   * GET /api/log/trend?granularity=hour|day&start=&end=
//!   * GET /api/log/top?by=user|model&limit=&start=&end=
//!   * GET /api/log/channel-stats
const std = @import("std");
const route = @import("route");
const db = @import("db");
const db_runtime = @import("db_runtime");
const gateway_core = @import("gateway_core");

const Runtime = db_runtime.Runtime;
const jsonify = route.jsonify;

/// 内嵌网关结算事件直接写入本地 `usage_logs`（不碰 user/billing 账本）。
/// 由单进程装配侧作为 gateway Recorder 注入，调用方负责提供自己的库连接。
pub fn recordGatewayEvent(store: *Runtime, event: *const gateway_core.records.UsageEvent) !void {
    const total = event.prompt_tokens +| event.completion_tokens;
    const cost_dollars = @as(f64, @floatFromInt(event.cost)) / gateway_core.gate.internal_units_per_dollar;

    _ = try store.exec(comptime db.sql(
        \\INSERT INTO usage_logs
        \\ (user_key, token_key, channel_key, model, prompt, completion, cached_tokens,
        \\  cache_creation_tokens, total_tokens, cost, duration_ms, first_token_ms, is_stream,
        \\  status_code, created_at)
        \\VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {now})
    ), .{
        event.user_key,
        event.token_key,
        event.channel_key,
        event.public_model,
        @as(i64, @intCast(event.prompt_tokens)),
        @as(i64, @intCast(event.completion_tokens)),
        @as(i64, @intCast(event.cached_tokens)),
        @as(i64, @intCast(event.cache_creation_tokens)),
        @as(i64, @intCast(total)),
        cost_dollars,
        @as(i64, event.duration_ms),
        @as(i64, event.first_token_ms),
        @as(i64, if (event.is_stream) 1 else 0),
        @as(i64, event.status_code),
    });
}

pub const routes = [_]route.Route{
    .{ .method = .get, .path = "/api/log/trend", .handler = handleTrend, .meta = route.access.admin },
    .{ .method = .get, .path = "/api/log/top", .handler = handleTop, .meta = route.access.admin },
    .{ .method = .get, .path = "/api/log/channel-stats", .handler = handleChannelStats, .meta = route.access.admin },
};

/// 默认统计窗口（天）。
const default_window_days: i64 = 30;

/// 读取查询参数并做百分号解码；返回的切片归 `a` 所有。
fn queryParam(a: std.mem.Allocator, query: []const u8, name: []const u8) !?[]const u8 {
    var it = std.mem.splitScalar(u8, query, '&');
    while (it.next()) |pair| {
        const eq = std.mem.indexOfScalar(u8, pair, '=') orelse continue;
        if (!std.mem.eql(u8, pair[0..eq], name)) continue;
        const raw = pair[eq + 1 ..];
        const buf = try a.alloc(u8, raw.len);
        return std.Uri.percentDecodeBackwards(buf, raw);
    }
    return null;
}

fn handleTrend(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const granularity = try queryParam(a, req.query, "granularity") orelse "hour";
    const bucket_sql = if (std.mem.eql(u8, granularity, "day"))
        "strftime('%Y-%m-%d', created_at)"
    else
        "strftime('%Y-%m-%dT%H:00:00Z', created_at)";
    const start = try queryParam(a, req.query, "start");
    const end = try queryParam(a, req.query, "end");

    var sql: std.ArrayList(u8) = .empty;
    defer sql.deinit(a);
    try sql.appendSlice(a, "SELECT ");
    try sql.appendSlice(a, bucket_sql);
    try sql.appendSlice(a,
        \\ AS bucket, model AS model_name,
        \\       SUM(total_tokens) AS tokens, SUM(cost) AS quota,
        \\       COUNT(*) AS calls, SUM(duration_ms) AS latency_ms,
        \\       SUM(first_token_ms) AS first_token_ms,
        \\       SUM(CASE WHEN first_token_ms > 0 THEN 1 ELSE 0 END) AS ft_calls,
        \\       SUM(prompt) AS prompt_tokens, SUM(completion) AS completion_tokens,
        \\       SUM(cached_tokens) AS cached_tokens, SUM(cache_creation_tokens) AS cache_creation_tokens
        \\FROM usage_logs
        \\WHERE 
    );
    if (start) |_| {
        try sql.appendSlice(a, "created_at >= ?");
    } else {
        try sql.appendSlice(a, try std.fmt.allocPrint(a, "created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-{d} days')", .{default_window_days}));
    }
    if (end != null) try sql.appendSlice(a, " AND created_at <= ?");
    try sql.appendSlice(a, " GROUP BY bucket, model_name ORDER BY bucket, model_name");

    const rows = if (start != null and end != null)
        try st.query(a, sql.items, .{ start.?, end.? })
    else if (start != null)
        try st.query(a, sql.items, .{start.?})
    else if (end != null)
        try st.query(a, sql.items, .{end.?})
    else
        try st.query(a, sql.items, .{});
    defer db.freeRows(a, rows);

    const TrendRow = struct {
        bucket: []const u8,
        model_name: []const u8,
        tokens: i64 = 0,
        quota: f64 = 0,
        calls: i64 = 0,
        latency_ms: i64 = 0,
        first_token_ms: i64 = 0,
        ft_calls: i64 = 0,
        prompt_tokens: i64 = 0,
        completion_tokens: i64 = 0,
        cached_tokens: i64 = 0,
        cache_creation_tokens: i64 = 0,
    };
    var out: std.ArrayList(TrendRow) = .empty;
    defer out.deinit(a);
    for (rows) |row| {
        try out.append(a, .{
            .bucket = try a.dupe(u8, try row.getText("bucket")),
            .model_name = try a.dupe(u8, try row.getText("model_name")),
            .tokens = try row.getInt("tokens"),
            .quota = try row.getReal("quota"),
            .calls = try row.getInt("calls"),
            .latency_ms = try row.getInt("latency_ms"),
            .first_token_ms = try row.getInt("first_token_ms"),
            .ft_calls = try row.getInt("ft_calls"),
            .prompt_tokens = try row.getInt("prompt_tokens"),
            .completion_tokens = try row.getInt("completion_tokens"),
            .cached_tokens = try row.getInt("cached_tokens"),
            .cache_creation_tokens = try row.getInt("cache_creation_tokens"),
        });
    }
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, out.items) };
}

fn handleTop(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const by = try queryParam(a, req.query, "by") orelse "user";
    if (!std.mem.eql(u8, by, "user") and !std.mem.eql(u8, by, "model")) {
        return route.badRequest(a, "by must be user or model");
    }
    const column = if (std.mem.eql(u8, by, "user")) "user_key" else "model";
    const limit = blk: {
        const raw = try queryParam(a, req.query, "limit") orelse break :blk @as(i64, 50);
        break :blk std.fmt.parseInt(i64, raw, 10) catch 50;
    };
    const start = try queryParam(a, req.query, "start");

    const sql = try std.fmt.allocPrint(a,
        \\SELECT {s} AS name, SUM(total_tokens) AS tokens, SUM(cost) AS quota, COUNT(*) AS calls
        \\FROM usage_logs WHERE {s}
        \\GROUP BY name ORDER BY tokens DESC LIMIT ?
    , .{ column, if (start != null)
        "created_at >= ?"
    else
        try std.fmt.allocPrint(a, "created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-{d} days')", .{default_window_days}) });
    defer a.free(sql);
    const rows = if (start) |s|
        try st.query(a, sql, .{ s, limit })
    else
        try st.query(a, sql, .{limit});
    defer db.freeRows(a, rows);

    const TopRow = struct { name: []const u8, tokens: i64 = 0, quota: f64 = 0, calls: i64 = 0, previous_tokens: i64 = 0 };
    var out: std.ArrayList(TopRow) = .empty;
    defer out.deinit(a);
    for (rows) |row| {
        try out.append(a, .{
            .name = try a.dupe(u8, try row.getText("name")),
            .tokens = try row.getInt("tokens"),
            .quota = try row.getReal("quota"),
            .calls = try row.getInt("calls"),
        });
    }
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, out.items) };
}

fn handleChannelStats(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const rows = try st.query(a, comptime db.sql(
        \\SELECT channel_key,
        \\       SUM(total_tokens) AS tokens, SUM(prompt) AS prompt_tokens,
        \\       SUM(cached_tokens) AS cached_tokens, SUM(cost) AS quota,
        \\       COUNT(*) AS calls, SUM(duration_ms) AS latency_ms,
        \\       SUM(first_token_ms) AS first_token_ms,
        \\       SUM(CASE WHEN first_token_ms > 0 THEN 1 ELSE 0 END) AS first_token_calls
        \\FROM usage_logs GROUP BY channel_key ORDER BY tokens DESC
    ), .{});
    defer db.freeRows(a, rows);

    const Row = struct {
        channel_key: []const u8,
        tokens: i64 = 0,
        prompt_tokens: i64 = 0,
        cached_tokens: i64 = 0,
        quota: f64 = 0,
        calls: i64 = 0,
        latency_ms: i64 = 0,
        first_token_ms: i64 = 0,
        first_token_calls: i64 = 0,
    };
    var out: std.ArrayList(Row) = .empty;
    defer out.deinit(a);
    for (rows) |row| {
        try out.append(a, .{
            .channel_key = try a.dupe(u8, try row.getText("channel_key")),
            .tokens = try row.getInt("tokens"),
            .prompt_tokens = try row.getInt("prompt_tokens"),
            .cached_tokens = try row.getInt("cached_tokens"),
            .quota = try row.getReal("quota"),
            .calls = try row.getInt("calls"),
            .latency_ms = try row.getInt("latency_ms"),
            .first_token_ms = try row.getInt("first_token_ms"),
            .first_token_calls = try row.getInt("first_token_calls"),
        });
    }
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, out.items) };
}
