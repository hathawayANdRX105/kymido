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
    // cost 列与 quota 视图统一使用内部计费单位（500_000 = $1），避免聚合时再换算。
    const cost_units: f64 = @floatFromInt(event.cost);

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
        cost_units,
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
        const parsed = std.fmt.parseInt(i64, raw, 10) catch 50;
        break :blk std.math.clamp(parsed, 1, 50);
    };
    const start = try queryParam(a, req.query, "start");
    const end = try queryParam(a, req.query, "end");

    var sql: std.ArrayList(u8) = .empty;
    defer sql.deinit(a);
    try sql.appendSlice(a, "SELECT ");
    try sql.appendSlice(a, column);
    try sql.appendSlice(a, " AS name, SUM(total_tokens) AS tokens, SUM(cost) AS quota, COUNT(*) AS calls FROM usage_logs WHERE ");
    if (start != null) {
        try sql.appendSlice(a, "created_at >= ?");
    } else {
        try sql.appendSlice(a, try std.fmt.allocPrint(a, "created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-{d} days')", .{default_window_days}));
    }
    if (end != null) try sql.appendSlice(a, " AND created_at <= ?");
    try sql.appendSlice(a, " GROUP BY name ORDER BY tokens DESC LIMIT ?");

    const rows = if (start != null and end != null)
        try st.query(a, sql.items, .{ start.?, end.?, limit })
    else if (start != null)
        try st.query(a, sql.items, .{ start.?, limit })
    else if (end != null)
        try st.query(a, sql.items, .{ end.?, limit })
    else
        try st.query(a, sql.items, .{limit});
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

// ---- 测试 ----

const testing = std.testing;

fn jsonF64(value: std.json.Value) f64 {
    return switch (value) {
        .integer => |n| @floatFromInt(n),
        .float => |f| f,
        else => unreachable,
    };
}

fn usageRecord(store: *Runtime, model: []const u8, channel: []const u8, user: []const u8, prompt: u64, completion: u64, cost: i64) !void {
    const event = gateway_core.records.UsageEvent{
        .token_key = "tok",
        .user_key = user,
        .channel_key = channel,
        .route_unit_key = "unit",
        .public_model = model,
        .upstream_model = model,
        .prompt_tokens = prompt,
        .completion_tokens = completion,
        .cached_tokens = 0,
        .is_stream = true,
        .first_token_ms = 100,
        .duration_ms = 400,
        .cost = cost,
        .status_code = 200,
        .error_message = null,
        .finish_reason = "stop",
    };
    try recordGatewayEvent(store, &event);
}

fn seedUsageAt(store: *Runtime, created_at: []const u8) !void {
    _ = try store.exec(comptime db.sql(
        \\INSERT INTO usage_logs
        \\ (user_key, token_key, channel_key, model, prompt, completion, cached_tokens,
        \\  cache_creation_tokens, total_tokens, cost, duration_ms, first_token_ms, is_stream,
        \\  status_code, created_at)
        \\VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, 400, 100, 1, 200, ?)
    ), .{ "u1", "tok", "ch-a", "gpt-a", @as(i64, 10), @as(i64, 5), @as(i64, 15), @as(f64, 250_000), created_at });
}

fn callRoute(a: std.mem.Allocator, store: *Runtime, handler: *const fn (std.mem.Allocator, *const route.Request, *const route.PathParams) anyerror!route.Response, query: []const u8) !route.Response {
    var context = route.HandlerContext{ .store = @ptrCast(store) };
    const req = route.Request{ .method = .get, .path = "/api/log", .query = query, .context = &context };
    return handler(a, &req, &.{});
}

test "recordGatewayEvent 以内部单位写入用量日志" {
    var arena = std.heap.ArenaAllocator.init(testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, testing.io, ":memory:");
    defer store.close();

    try usageRecord(&store, "gpt-a", "ch-a", "u1", 100, 50, 250_000);

    const rows = try store.query(a, "SELECT model, prompt, completion, total_tokens, cost, is_stream FROM usage_logs", .{});
    try testing.expectEqual(@as(usize, 1), rows.len);
    try testing.expectEqualStrings("gpt-a", try rows[0].getText("model"));
    try testing.expectEqual(@as(i64, 100), try rows[0].getInt("prompt"));
    try testing.expectEqual(@as(i64, 50), try rows[0].getInt("completion"));
    try testing.expectEqual(@as(i64, 150), try rows[0].getInt("total_tokens"));
    // 不再除以 500_000：cost 列保持内部单位。
    try testing.expectApproxEqAbs(@as(f64, 250_000), try rows[0].getReal("cost"), 1e-6);
    try testing.expectEqual(@as(i64, 1), try rows[0].getInt("is_stream"));
}

test "usage trend 按天分桶、时间窗过滤并返回内部单位 quota" {
    var arena = std.heap.ArenaAllocator.init(testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, testing.io, ":memory:");
    defer store.close();

    try seedUsageAt(&store, "2026-12-01T10:00:00Z");
    try seedUsageAt(&store, "2026-12-02T10:00:00Z");

    const day = try callRoute(a, &store, handleTrend, "granularity=day&start=2026-12-02T00:00:00Z&end=2026-12-02T23:59:59Z");
    try testing.expectEqual(@as(u16, 200), day.status);
    const parsed = try std.json.parseFromSlice(std.json.Value, a, day.body, .{});
    const items = parsed.value.array.items;
    try testing.expectEqual(@as(usize, 1), items.len);
    try testing.expectEqualStrings("2026-12-02", items[0].object.get("bucket").?.string);
    try testing.expectEqual(@as(i64, 15), items[0].object.get("tokens").?.integer);
    try testing.expectApproxEqAbs(@as(f64, 250_000), jsonF64(items[0].object.get("quota").?), 1e-6);
    try testing.expectEqual(@as(i64, 1), items[0].object.get("calls").?.integer);
}

test "usage top 同时应用 start 与 end 边界" {
    var arena = std.heap.ArenaAllocator.init(testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, testing.io, ":memory:");
    defer store.close();

    try seedUsageAt(&store, "2026-12-01T10:00:00Z");
    try seedUsageAt(&store, "2026-12-05T10:00:00Z");

    // 上一周期窗口（12-01..12-02）不能把 12-05 的用量算进活跃用户。
    const response = try callRoute(a, &store, handleTop, "by=user&limit=50&start=2026-12-01T00:00:00Z&end=2026-12-02T23:59:59Z");
    try testing.expectEqual(@as(u16, 200), response.status);
    const parsed = try std.json.parseFromSlice(std.json.Value, a, response.body, .{});
    try testing.expectEqual(@as(usize, 1), parsed.value.array.items.len);
    try testing.expectEqual(@as(i64, 15), parsed.value.array.items[0].object.get("tokens").?.integer);

    const empty = try callRoute(a, &store, handleTop, "by=user&start=2026-12-03T00:00:00Z&end=2026-12-04T23:59:59Z");
    const empty_parsed = try std.json.parseFromSlice(std.json.Value, a, empty.body, .{});
    try testing.expectEqual(@as(usize, 0), empty_parsed.value.array.items.len);

    const bad = try callRoute(a, &store, handleTop, "by=channel");
    try testing.expectEqual(@as(u16, 400), bad.status);

    const by_model = try callRoute(a, &store, handleTop, "by=model&end=2026-12-02T00:00:00Z");
    const model_parsed = try std.json.parseFromSlice(std.json.Value, a, by_model.body, .{});
    try testing.expectEqual(@as(usize, 1), model_parsed.value.array.items.len);
    try testing.expectEqualStrings("gpt-a", model_parsed.value.array.items[0].object.get("name").?.string);
}

test "usage channel-stats 聚合每渠道用量并保留首字节调用数" {
    var arena = std.heap.ArenaAllocator.init(testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, testing.io, ":memory:");
    defer store.close();

    try seedUsageAt(&store, "2026-12-01T10:00:00Z");
    try seedUsageAt(&store, "2026-12-02T10:00:00Z");

    const response = try callRoute(a, &store, handleChannelStats, "");
    const parsed = try std.json.parseFromSlice(std.json.Value, a, response.body, .{});
    const row = parsed.value.array.items[0].object;
    try testing.expectEqualStrings("ch-a", row.get("channel_key").?.string);
    try testing.expectEqual(@as(i64, 30), row.get("tokens").?.integer);
    try testing.expectEqual(@as(i64, 2), row.get("calls").?.integer);
    try testing.expectApproxEqAbs(@as(f64, 500_000), jsonF64(row.get("quota").?), 1e-6);
    try testing.expectEqual(@as(i64, 2), row.get("first_token_calls").?.integer);
}
