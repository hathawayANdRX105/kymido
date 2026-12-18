//! 网关控制面在管理侧的 service API：给独立运行的 gateway 进程提供目录与用量回传。
//!
//! 数据面进程（`kymido-gateway`，见 `g1-gateway/`）启动时读取
//! `GET /api/gateway/catalog` 并周期重载；请求结束后回传 `POST /api/gateway/usage`。
//! 两者都用 `X-Gateway-Control-Token` 认证（`GATEWAY_CONTROL_TOKEN`）。
//!
//! 本文件不关心 HTTP 路由或进程启动；只拥有鉴权、目录导出与用量回传的服务逻辑。

const std = @import("std");
const route = @import("route");
const db = @import("db");
const core = @import("core");
const control_wire = @import("gateway_control_wire");
const gateway_core = @import("gateway_core");
const db_runtime = @import("db_runtime");
const gateway_catalog = @import("gateway_catalog.zig");

// ── 路由 ─────────────────────────────────────────────────

pub const routes = [_]route.Route{
    .{ .method = .get, .path = "/api/gateway/catalog", .handler = handleGatewayCatalog, .meta = route.access.control },
    .{ .method = .post, .path = "/api/gateway/usage", .handler = handleGatewayUsage, .meta = route.access.control },
};

fn handleGatewayCatalog(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const body = catalogJson(
        a,
        st,
        req.header(control_token_header),
        route.context(req).control_token,
    ) catch |e| switch (e) {
        error.Unauthorized => return try route.errorResponse(a, .unauthorized, "invalid control token"),
        else => return e,
    };
    return .{ .status = 200, .content_type = "application/json", .body = body };
}

fn handleGatewayUsage(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    authorizeControl(req.header(control_token_header), route.context(req).control_token) catch
        return try route.errorResponse(a, .unauthorized, "invalid control token");
    const st: *Runtime = route.storeAs(req, Runtime);
    recordUsage(a, st, req.body) catch |e| switch (e) {
        error.InvalidUsageEvent => return try route.badRequest(a, "invalid usage event"),
        else => return e,
    };
    return .{ .status = 204, .content_type = null, .body = "" };
}

/// 把一条网关结算事件写入本地 `usage_logs`（本机存储，不碰 user/billing 账本）。
fn recordUsage(a: Allocator, store: *Runtime, body: []const u8) !void {
    const outcome = try UsageEvent.fromJson(a, body);
    var event = switch (outcome) {
        .value => |value| value,
        .failure => |failure| {
            var owned = failure;
            owned.deinit(a);
            return error.InvalidUsageEvent;
        },
    };
    defer event.deinit(a);

    const id = try core.newKey(a);
    defer a.free(id);
    const total = event.prompt_tokens +| event.completion_tokens;
    const cost_dollars = @as(f64, @floatFromInt(event.cost)) / gateway_core.gate.internal_units_per_dollar;

    _ = try store.exec(comptime db.sql(
        \\INSERT INTO usage_logs
        \\ (id, user_key, token_key, channel_key, model, prompt, completion, cached_tokens,
        \\  cache_creation_tokens, total_tokens, cost, duration_ms, first_token_ms, is_stream,
        \\  status_code, created_at)
        \\VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {now})
    ), .{
        id,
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

const Allocator = std.mem.Allocator;
const Runtime = db_runtime.Runtime;
const UsageEvent = gateway_core.records.UsageEvent;

/// 独立数据面用于认证控制请求的请求头。
pub const control_token_header = "X-Gateway-Control-Token";
/// 期望控制令牌所在的环境变量。
pub const control_token_env = "GATEWAY_CONTROL_TOKEN";

/// 服务层失败；调用方必须把它们翻译成协议响应。
pub const Error = error{
    /// 控制令牌缺失、为空或不匹配。
    Unauthorized,
};

/// 常量时间比较 `presented` 与 `expected`，不泄漏字节位置。
/// 期望值为空表示未配置控制访问，一律拒绝。
pub fn authorizeControl(presented: ?[]const u8, expected: []const u8) Error!void {
    if (expected.len == 0) return error.Unauthorized;
    const token = presented orelse return error.Unauthorized;

    var expected_digest: [32]u8 = undefined;
    var presented_digest: [32]u8 = undefined;
    std.crypto.hash.sha2.Sha256.hash(expected, &expected_digest, .{});
    std.crypto.hash.sha2.Sha256.hash(token, &presented_digest, .{});
    if (!std.crypto.timing_safe.eql([32]u8, expected_digest, presented_digest)) {
        return error.Unauthorized;
    }
}

/// 返回独立数据面的目录 JSON（渠道、路由单元与模型价格）。
pub fn catalogJson(
    a: Allocator,
    store: *Runtime,
    presented_token: ?[]const u8,
    expected_token: []const u8,
) ![]u8 {
    try authorizeControl(presented_token, expected_token);

    var catalog = try loadCatalog(a, store);
    defer catalog.deinit(a);
    return catalog.toJson(a);
}

fn loadCatalog(a: Allocator, store: *Runtime) !control_wire.CatalogWire {
    if (store.conn) |*conn| return gateway_catalog.load(a, conn);

    var leased = try store.acquireRequest();
    defer leased.releaseRequest();
    return gateway_catalog.load(a, &leased.conn.?);
}
