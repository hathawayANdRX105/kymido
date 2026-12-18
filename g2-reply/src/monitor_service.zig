//! 渠道探活域 —— 对应 ui/api/monitor.ts。
//!
//! 覆盖端点：
//!   * GET /api/monitor                    —— 全渠道可用性概览（最近一次探活状态）
//!   * GET /api/monitor/:key              —— 单渠道探活历史
//!   * POST /api/monitor/:key             —— 触发一次探活
//!
//! 真实探活需要向渠道上游发 LLM 请求（网关数据面能力）。v1 的 probe
//! 仅做 TCP/HTTP 连通性检查（对 base_url 发 HEAD 请求），LLM 语义探活
//! 等数据面就绪后接入。
//!
//! 层规则：api -> core, dto, db。不 import http 与 main。

const std = @import("std");
const route = @import("route");
const core = @import("core");
const dto = @import("dto");
const db = @import("db");
const channel = @import("channel_service.zig");
const upstream_probe = @import("upstream_probe.zig");

const Runtime = @import("db_runtime").Runtime;

// ── 本域路由与处理入口（与业务、查询同文件） ─────────────────────

/// 渠道探活路由。
pub const routes = [_]route.Route{
    .{ .method = .get, .path = "/api/monitor", .handler = handleMonitorOverview, .meta = route.access.admin },
    .{ .method = .get, .path = "/api/monitor/:key", .handler = handleMonitorHistory, .meta = route.access.admin },
    .{ .method = .post, .path = "/api/monitor/:key", .handler = handleMonitorProbe, .meta = route.access.admin },
};

fn handleMonitorOverview(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    // /api/monitor?days=N —— 分页的按渠道可用性；前端用 listAllPages 收齐。
    const pq = try pageQuery(a, req, db.page_size_default);
    const days = normalizeDays(try queryParam(a, req.query, "days"));
    const page = try availability(a, st, days, pq.page, pq.size);
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, page) };
}

fn handleMonitorHistory(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const days = normalizeDays(try queryParam(a, req.query, "days"));
    // size 优先；旧前端传来的 limit 只作为 size 缺失时的回退。
    const pq = route.parsePageQuery(
        try queryParam(a, req.query, "page"),
        try queryParam(a, req.query, "size"),
        try queryParam(a, req.query, "limit"),
        history_size_fallback,
    );
    const channel_availability = (try channelAvailability(a, st, key, days)) orelse
        return try notFound(a, "channel not found");
    const hist = try history(a, st, key, pq.page, pq.size);
    const view = dto.ChannelMonitorView{
        .history = hist.items,
        .availability = channel_availability,
        .history_total = hist.total,
        .history_page = hist.page,
        .history_size = hist.size,
    };
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, view) };
}

fn handleMonitorProbe(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const creds = (try channel.getProbeCredentials(a, st, key)) orelse
        return try notFound(a, "channel not found");
    const probe_body = if (req.body.len > 0)
        (std.json.parseFromSliceLeaky(MonitorProbeBody, a, req.body, .{}) catch
            return try badRequest(a, "invalid JSON body"))
    else
        MonitorProbeBody{};
    const model_name = if (probe_body.model) |m| (if (m.len > 0) m else null) else null;
    const chosen_model = model_name orelse
        (if (creds.test_model) |tm| (if (tm.len > 0) tm else null) else null) orelse
        firstUpstreamModel(creds.models) orelse
        return try badRequest(a, "test_model or channel model is required");
    const custom_headers = try upstream_probe.headersFromSettings(a, creds.settings);
    st.releaseRequest();
    const res = upstream_probe.probeChannel(
        a,
        st.io,
        creds.channel_type,
        creds.base_url,
        creds.first_key,
        chosen_model,
        custom_headers,
    );
    const status_text: []const u8 = if (res.ok) "ok" else "error";
    recordWithError(a, st, key, status_text, res.latency_ms, res.model, res.error_msg) catch
        return try envelope(a, .internal, "probe record failed");
    return .{
        .status = 200,
        .content_type = "application/json",
        .body = try jsonify(a, .{
            .ok = res.ok,
            .status = status_text,
            .status_code = res.status_code,
            .latency_ms = res.latency_ms,
            .model = res.model,
            .error_msg = res.error_msg,
        }),
    };
}

const jsonify = route.jsonify;
const notFound = route.notFound;
const badRequest = route.badRequest;
const pageQuery = route.pageQuery;
const queryParam = route.queryParam;
const envelope = route.errorResponse;

const MonitorProbeBody = struct {
    model: ?[]const u8 = null,
};

fn firstUpstreamModel(models: std.json.Value) ?[]const u8 {
    const arr = switch (models) {
        .array => |items| items,
        else => return null,
    };
    for (arr.items) |item| {
        switch (item) {
            .string => |s| if (s.len > 0) return s,
            .object => |obj| {
                if (obj.get("upstream")) |u| switch (u) {
                    .string => |s| if (s.len > 0) return s,
                    else => {},
                };
                if (obj.get("alias")) |al| switch (al) {
                    .string => |s| if (s.len > 0) return s,
                    else => {},
                };
            },
            else => {},
        }
    }
    return null;
}

/// 探活时间窗的缺省与上限（天）。
pub const days_fallback: i64 = 90;
pub const days_max: i64 = 365;
/// 单渠道历史的每页缺省条数（与前端 limit 的默认值一致）。
pub const history_size_fallback: usize = 30;

/// 归一化天数：非正数取缺省，超过上限按上限。
fn clampDays(days: i64) i64 {
    if (days <= 0) return days_fallback;
    return @min(days, days_max);
}

/// 解析 `days` 查询参数：缺省/非法/非正数 → 90，上限 365。
pub fn normalizeDays(raw: ?[]const u8) i64 {
    const text = raw orelse return days_fallback;
    return clampDays(std.fmt.parseInt(i64, text, 10) catch return days_fallback);
}

/// 时间窗参数统一绑定为浮点数：pg 的窗口表达式要求 double precision，
/// sqlite 的 printf('%d') 会把数值实参转成整数。
fn daysArg(days: i64) f64 {
    return @floatFromInt(days);
}

/// 可选数值投影成线上值：没有数据时显式 null（不是省略字段）。
fn numOrNull(value: ?db.Value) std.json.Value {
    const v = value orelse return .null;
    return switch (v) {
        .null => .null,
        .int => |n| .{ .float = @floatFromInt(n) },
        .real => |f| .{ .float = f },
        else => .null,
    };
}

fn availabilityView(row: db.Row, days: i64) !dto.MonitorAvailabilityView {
    const total = try row.getInt("total");
    const ok_count = try row.getInt("ok_count");
    const ratio: std.json.Value = if (total > 0)
        .{ .float = @as(f64, @floatFromInt(ok_count)) / @as(f64, @floatFromInt(total)) }
    else
        .null;
    return .{
        .channel_key = try row.getText("channel_key"),
        .days = days,
        .total = total,
        .ok_count = ok_count,
        .availability = ratio,
        .avg_latency_ms = numOrNull(row.get("avg_latency_ms")),
    };
}

/// 分页列出各渠道近 `days` 天的探活可用性。
/// 每渠道恰好一行（GROUP BY 渠道主键），同一时间戳的多条探活不会
/// 让渠道行重复；没有探活的渠道指标为 null，不编造 100%。
pub fn availability(
    a: std.mem.Allocator,
    store: *Runtime,
    days: i64,
    page: usize,
    size: usize,
) !dto.MonitorAvailabilityPage {
    const days_n = clampDays(days);
    const page_no = db.normalizePage(page);
    const limit_size = db.clampPageSize(size);

    // 统计全部渠道在最近时间窗口内的探活总数、成功数和平均延迟。
    const monitor_availability_all = comptime db.sql(
        \\SELECT c.key AS channel_key,
        \\       COUNT(m.id) AS total,
        \\       COALESCE(SUM(CASE WHEN m.status = 'ok' THEN 1 ELSE 0 END), 0) AS ok_count,
        \\       AVG(m.latency_ms) AS avg_latency_ms
        \\FROM channel c
        \\LEFT JOIN monitor_history m
        \\       ON m.channel_key = c.key
        \\      AND {within_days:m.created_at}
        \\GROUP BY c.key
        \\ORDER BY c.key
        \\LIMIT ? OFFSET ?
    );

    const totals = try store.query(a, comptime db.sql("SELECT COUNT(*) AS n FROM channel"), .{});
    const total: usize = @intCast(try totals[0].getInt("n"));

    const rows = try store.query(a, monitor_availability_all, .{
        daysArg(days_n), @as(i64, @intCast(limit_size)), db.pageOffset(page_no, limit_size),
    });

    // 不释放：视图借用行文本，请求 arena 统一回收。
    const views = try a.alloc(dto.MonitorAvailabilityView, rows.len);

    for (rows, views) |row, *v| v.* = try availabilityView(row, days_n);

    return .{ .items = views, .total = total, .page = page_no, .size = limit_size };
}

/// 单渠道近 `days` 天的可用性；渠道不存在返回 null。
pub fn channelAvailability(
    a: std.mem.Allocator,
    store: *Runtime,
    channel_key: []const u8,
    days: i64,
) !?dto.MonitorAvailabilityView {
    const days_n = clampDays(days);

    // 统计单个渠道在最近时间窗口内的探活总数、成功数和平均延迟。
    const monitor_availability_channel = comptime db.sql(
        \\SELECT c.key AS channel_key,
        \\       COUNT(m.id) AS total,
        \\       COALESCE(SUM(CASE WHEN m.status = 'ok' THEN 1 ELSE 0 END), 0) AS ok_count,
        \\       AVG(m.latency_ms) AS avg_latency_ms
        \\FROM channel c
        \\LEFT JOIN monitor_history m
        \\       ON m.channel_key = c.key
        \\      AND {within_days:m.created_at}
        \\WHERE c.key = ?
        \\GROUP BY c.key
    );

    const rows = try store.query(a, monitor_availability_channel, .{
        daysArg(days_n), channel_key,
    });

    if (rows.len == 0) return null;

    return try availabilityView(rows[0], days_n);
}

/// 一页探活历史及分页元数据。
pub const HistoryPage = struct {
    items: []dto.MonitorHistoryView,
    total: usize,
    page: usize,
    size: usize,
};

/// 分页查询单渠道探活历史（created_at 倒序）。
/// `id` 是唯一键，作为同一时间戳时的稳定兜底：最近插入的那条排在最前。
pub fn history(
    a: std.mem.Allocator,
    store: *Runtime,
    channel_key: []const u8,
    page: usize,
    size: usize,
) !HistoryPage {
    const page_no = db.normalizePage(page);
    const limit_size = db.clampPageSize(size);

    // 统计该渠道的探活记录总数。
    const totals = try store.query(a, comptime db.sql(
        "SELECT COUNT(*) AS n FROM monitor_history m WHERE m.channel_key = ?",
    ), .{channel_key});
    const total: usize = @intCast(try totals[0].getInt("n"));

    // 分页读取探活历史，按创建时间和 id 倒序排列。
    const rows = try store.query(a, comptime db.sql(
        \\SELECT m.id, m.channel_key, c.name AS channel_name, m.model,
        \\       m.status, m.latency_ms, m.error_msg, m.created_at
        \\FROM monitor_history m JOIN channel c ON c.key = m.channel_key
        \\WHERE m.channel_key = ? ORDER BY m.created_at DESC, m.id DESC LIMIT ? OFFSET ?
    ), .{ channel_key, @as(i64, @intCast(limit_size)), db.pageOffset(page_no, limit_size) });

    // 不释放：视图借用行文本，请求 arena 统一回收。
    const views = try a.alloc(dto.MonitorHistoryView, rows.len);

    for (rows, views) |row, *v| {
        const status = try row.getText("status");
        const message = try row.getText("error_msg");
        const ok = std.mem.eql(u8, status, "ok");
        v.* = .{
            .id = try row.getText("id"),
            .channel_key = try row.getText("channel_key"),
            .channel_name = try row.getText("channel_name"),
            .model = try row.getText("model"),
            .status = status,
            .error_msg = message,
            .ok = ok,
            .latency_ms = try row.getInt("latency_ms"),
            // 存储只有 status/error_msg：ok 之外的状态本身就是错误种类。
            .error_kind = if (ok) "" else status,
            .message = message,
            .created_at = try row.getText("created_at"),
        };
    }
    return .{ .items = views, .total = total, .page = page_no, .size = limit_size };
}

/// 记录一次探活结果（网关数据面探活循环写入；管理面手动探活也走这里）。
pub fn record(
    a: std.mem.Allocator,
    store: *Runtime,
    channel_key: []const u8,
    status: []const u8,
    latency_ms: i64,
    model: []const u8,
) !void {
    return recordWithError(a, store, channel_key, status, latency_ms, model, "");
}

pub fn recordWithError(
    a: std.mem.Allocator,
    store: *Runtime,
    channel_key: []const u8,
    status: []const u8,
    latency_ms: i64,
    model: []const u8,
    error_msg: []const u8,
) !void {
    const monitor_insert = comptime db.sql(
        \\INSERT INTO monitor_history (id, channel_key, status, latency_ms, model, error_msg, created_at)
        \\VALUES (?, ?, ?, ?, ?, ?, {now})
    );
    const key = try core.newKey(a);
    _ = store.exec(monitor_insert, .{ key, channel_key, status, latency_ms, model, error_msg }) catch return error.MonitorWriteFailed;
}

/// 测试辅助：按给定时间戳插入一条探活记录。
fn insertProbeForTest(
    store: *Runtime,
    id: []const u8,
    channel_key: []const u8,
    status: []const u8,
    latency_ms: i64,
    at: []const u8,
) !void {
    _ = try store.exec(comptime db.sql(
        \\INSERT INTO monitor_history (id, channel_key, status, latency_ms, model, error_msg, created_at)
        \\VALUES (?, ?, ?, ?, 'gpt-5', '', ?)
    ), .{ id, channel_key, status, latency_ms, at });
}

test "无探测记录时可用性指标显式返回 NULL" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    const ch = @import("channel_service.zig");
    const v = try ch.create(a, &store, .{ .name = "probe-me", .base_url = "https://x" });

    // 从未探活：列表仍包含该渠道，但指标必须是显式 null。
    const page = try availability(a, &store, days_fallback, 1, 20);
    try std.testing.expectEqual(@as(usize, 1), page.total);
    try std.testing.expectEqual(@as(usize, 1), page.items.len);
    try std.testing.expectEqual(@as(i64, 0), page.items[0].total);
    try std.testing.expectEqual(@as(i64, 0), page.items[0].ok_count);
    try std.testing.expectEqual(std.json.Value.null, page.items[0].availability);
    try std.testing.expectEqual(std.json.Value.null, page.items[0].avg_latency_ms);

    // 单渠道视图同样如此。
    const one = (try channelAvailability(a, &store, v.key, days_fallback)).?;
    try std.testing.expectEqual(std.json.Value.null, one.availability);
    try std.testing.expectEqual(std.json.Value.null, one.avg_latency_ms);

    // 没有历史页。
    const hist = try history(a, &store, v.key, 1, history_size_fallback);
    try std.testing.expectEqual(@as(usize, 0), hist.total);
    try std.testing.expectEqual(@as(usize, 0), hist.items.len);

    // 未知渠道没有可用性行。
    try std.testing.expect((try channelAvailability(a, &store, "no-such-channel", days_fallback)) == null);
}

test "探测时间相同时结果稳定且渠道不重复" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    const ch = @import("channel_service.zig");
    const ch1 = try ch.create(a, &store, .{ .name = "one", .base_url = "https://one" });
    const ch2 = try ch.create(a, &store, .{ .name = "two", .base_url = "https://two" });

    // 未来时间戳保证落在任何 now-days 窗口内，且多条探活时间完全相等。
    const tied = "2999-01-01T00:00:00Z";
    try insertProbeForTest(&store, "probe-a", ch1.key, "ok", 10, tied);
    try insertProbeForTest(&store, "probe-b", ch1.key, "error", 20, tied);
    try insertProbeForTest(&store, "probe-c", ch1.key, "ok", 30, tied);
    try insertProbeForTest(&store, "probe-d", ch2.key, "ok", 40, tied);

    // 同一时间戳的探活不会让渠道行重复：每个渠道恰好一行。
    const page = try availability(a, &store, days_fallback, 1, 20);
    try std.testing.expectEqual(@as(usize, 2), page.total);
    try std.testing.expectEqual(@as(usize, 2), page.items.len);
    for (page.items, 0..) |item, i| {
        if (i > 0) try std.testing.expect(!std.mem.eql(u8, page.items[i - 1].channel_key, item.channel_key));
    }

    const one = (try channelAvailability(a, &store, ch1.key, days_fallback)).?;
    try std.testing.expectEqual(@as(i64, 3), one.total);
    try std.testing.expectEqual(@as(i64, 2), one.ok_count);

    // 历史顺序确定：created_at 相同 → id 倒序，最近插入的 id 排最前。
    const hist = try history(a, &store, ch1.key, 1, history_size_fallback);
    try std.testing.expectEqual(@as(usize, 3), hist.total);
    try std.testing.expectEqual(@as(usize, 3), hist.items.len);
    try std.testing.expectEqualStrings("probe-c", hist.items[0].id);
    try std.testing.expectEqualStrings("probe-b", hist.items[1].id);
    try std.testing.expectEqualStrings("probe-a", hist.items[2].id);
    try std.testing.expect(hist.items[0].ok);
    try std.testing.expectEqualStrings("error", hist.items[1].error_kind);

    // 再查一次顺序不变；分页不重叠。
    const p1 = try history(a, &store, ch1.key, 1, 2);
    const p2 = try history(a, &store, ch1.key, 2, 2);
    try std.testing.expectEqual(@as(usize, 2), p1.items.len);
    try std.testing.expectEqual(@as(usize, 1), p2.items.len);
    try std.testing.expectEqualStrings("probe-c", p1.items[0].id);
    try std.testing.expectEqualStrings("probe-a", p2.items[0].id);
}
