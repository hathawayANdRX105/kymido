const std = @import("std");
const route = @import("route");
const db_runtime = @import("db_runtime");

/// 认证与请求租约的具体实现由产品注入：Foundation 不知道用户表、
/// JWT 结构或数据面控制协议，因此这些策略保持在拥有它们的业务包。
///
/// `auth`：解析 Bearer access token，返回不透明的 claims 指针供 handler 重新解释。
/// `control`：校验数据面控制凭据。
/// `claim_claims`/`claim_sub`/`claim_role`：从 claims 读取网线所需字段。
pub const Auth = struct {
    context: *anyopaque,
    verify_access: *const fn (ctx: *anyopaque, a: std.mem.Allocator, store: *db_runtime.Runtime, jwt_secret: []const u8, token: []const u8) anyerror!*anyopaque,
    control_authorize: ?*const fn (ctx: *anyopaque, presented: ?[]const u8, expected: []const u8) anyerror!void = null,
    claim_sub: *const fn (claims: *const anyopaque) []const u8,
    claim_role: *const fn (claims: *const anyopaque) i64,
};

/// pipeline —— 所有协议版本共享的单条线性请求路径。
/// 这里没有中间件链（没有洋葱）：每一步都是按固定顺序
/// 调用的普通函数。横切关注点（认证、审计、限流）
/// 作为 `steps` 中的显式条目加入，绝不包在 handler
/// 外面，因此顺序一屏可见，且每一步
/// 都能独立单测。
///
/// 两种传输（mi-http 的 HTTP/1.1 与 HTTP/2）把线上字节解码成
/// `Request`，调用 `run`，再把 `Response` 序列化回各自的线上格式——
/// 因此各协议版本行为一致。
/// 与传输无关的请求，已从线上解码。
pub const Request = struct {
    method: Method,
    /// 不含查询串的路径。
    path: []const u8,
    query: []const u8 = "",
    headers: []const Header = &.{},
    body: []const u8 = "",
    /// 请求租约（存储绑定时由传输层设置）；null = 跳过认证（管道测试）。
    auth: ?*db_runtime.Runtime = null,
    /// 产品配置句柄，业务 handler 自行解释。
    cfg: ?*const anyopaque = null,
    /// 进程配置中的 JWT 签名密钥；不属于数据库运行时。
    jwt_secret: []const u8 = "",
    /// 独立数据面控制面凭据；进程启动时配置一次。空 = 控制路由 fail closed。
    control_token: []const u8 = "",
    /// 已校验的 claims，由认证步骤为受保护路由填入；不透明指针。
    claims: ?*anyopaque = null,
    /// 本请求使用的认证策略。
    auth_policy: ?Auth = null,

    pub const Method = route.Method;
    pub const Header = route.Header;

    pub fn header(self: *const Request, name: []const u8) ?[]const u8 {
        for (self.headers) |candidate| {
            if (std.ascii.eqlIgnoreCase(candidate.name, name)) return candidate.value;
        }
        return null;
    }
};

pub const Response = route.Response;

/// 产品入口装配好的路由视图。
///
/// `router` 由 `route.Router.init` 用选中的业务路由表构造；`pipeline`
/// 只消费匹配结果，不持有或重排路由。
pub const Assembly = struct {
    router: *const route.Router,
    /// 产品级上下文（例如 harness runtime）；业务 handler 自行解释。
    app_context: ?*anyopaque = null,
};

/// 一个管线步骤：提前应答（返回 Response）或放行（返回 null）。
const Step = struct {
    name: []const u8,
    apply: *const fn (a: std.mem.Allocator, req: *Request, assembly: *const Assembly) anyerror!?Response,
};

/// 固定的管线顺序。新增横切关注点 = 在这里加一条
/// 条目，而不是包一层。
const steps = [_]Step{
    .{ .name = "auth", .apply = authStep },
};

/// 认证步骤：认证端点直接放行（它们本身就是凭据交换）；
/// 其余一切都需要有效的 Bearer access token。该步骤通过
/// 绑定在 `req.auth` 上的认证服务解析该 token。
const ADMIN_ROLE: i64 = 10;

fn authStep(a: std.mem.Allocator, req: *Request, assembly: *const Assembly) anyerror!?Response {
    const matched = assembly.router.match(req.method, req.path) orelse return null;
    const access = route.accessFromMeta(matched.route.meta) catch
        return try route.errorResponse(a, .internal, "invalid route access");
    if (access == .public) return null;

    // 控制面是进程间服务凭据：不使用用户 JWT，且空期望值一律拒绝。
    if (access == .control) {
        const policy = req.auth_policy orelse return try route.errorResponse(a, .internal, "control policy unavailable");
        const authorize = policy.control_authorize orelse return try route.errorResponse(a, .internal, "control policy unavailable");
        authorize(policy.context, req.header("X-Gateway-Control-Token"), req.control_token) catch
            return try route.errorResponse(a, .unauthorized, "invalid control token");
        return null;
    }

    const store_handle = req.auth orelse return null;
    const policy = req.auth_policy orelse return try route.errorResponse(a, .internal, "auth policy unavailable");
    const bearer = req.header("authorization") orelse
        return try route.errorResponse(a, .unauthorized, "missing bearer token");
    if (!std.mem.startsWith(u8, bearer, "Bearer ")) {
        return try route.errorResponse(a, .unauthorized, "missing bearer token");
    }
    const claims = policy.verify_access(policy.context, a, store_handle, req.jwt_secret, bearer["Bearer ".len..]) catch |e| switch (e) {
        error.TokenExpired => return try route.errorResponse(a, .token_expired, "token expired"),
        else => return try route.errorResponse(a, .invalid_api_key, "invalid token"),
    };
    req.claims = claims;
    if (access == .admin and policy.claim_role(claims) < ADMIN_ROLE) {
        return try route.errorResponse(a, .forbidden, "admin role required");
    }
    return null;
}

/// 让请求穿过管线。`store` 携带 handler 需要的、
/// 依赖存储的服务（仅在测试管道时可为 null）。返回的
/// Response 借用 `a` 的内存；调用方须在自己的
/// 每请求 arena 重置前完成序列化。
pub fn run(a: std.mem.Allocator, req: *Request, store: ?*db_runtime.Runtime, assembly: *const Assembly) !Response {
    const st = store orelse return runPipeline(a, req, null, assembly);
    var leased = st.acquireRequest() catch |e| switch (e) {
        error.DbBusy => return route.errorResponse(a, .catalog_not_ready, "database connection pool busy"),
        else => return e,
    };
    defer leased.releaseRequest();

    // 认证与业务处理都使用同一个租约 Runtime，因此一个请求内的所有语句
    //（包括 BEGIN/COMMIT）都落在同一条连接上。
    const previous_auth = req.auth;
    req.auth = &leased;
    defer req.auth = previous_auth;
    return runPipeline(a, req, &leased, assembly);
}

fn runPipeline(a: std.mem.Allocator, req: *Request, store: ?*db_runtime.Runtime, assembly: *const Assembly) !Response {
    // 未知管理路由必须在认证前返回 404，不能变成 401。
    if (assembly.router.match(req.method, req.path) == null) {
        return route.errorResponse(a, .not_found, "not found");
    }
    for (steps) |step| {
        if (try step.apply(a, req, assembly)) |early| return early;
    }
    return dispatch(a, req, store, assembly);
}

/// 把已认证请求交给匹配到的业务 handler；本层只做传输映射，不承载业务分支。
fn dispatch(a: std.mem.Allocator, req: *Request, store: ?*db_runtime.Runtime, assembly: *const Assembly) !Response {
    const matched = assembly.router.match(req.method, req.path) orelse
        return route.errorResponse(a, .not_found, "not found");

    const st = store orelse return route.errorResponse(a, .not_found, "storage unavailable");

    var handler_context = route.HandlerContext{
        .store = st,
        .cfg = if (req.cfg) |g| g else null,
        .claims = req.claims,
        .user_key = if (req.claims) |c| if (req.auth_policy) |p| p.claim_sub(c) else null else null,
        .user_role = if (req.claims) |c| if (req.auth_policy) |p| p.claim_role(c) else null else null,
        .app_context = assembly.app_context,
        .jwt_secret = req.jwt_secret,
        .control_token = req.control_token,
    };
    var routed = route.Request{
        .method = req.method,
        .path = req.path,
        .query = req.query,
        .headers = req.headers,
        .body = req.body,
        .context = &handler_context,
    };
    return matched.route.handler(a, &routed, &matched.params);
}

const test_groups = [_][]const route.Route{
    &public_routes,
    &user_routes,
    &admin_routes,
    &control_routes,
};

fn fakeVerify(ctx: *anyopaque, a: std.mem.Allocator, _: *db_runtime.Runtime, _: []const u8, token: []const u8) anyerror!*anyopaque {
    _ = a;
    _ = ctx;
    const claims = try test_allocator.create(FakeClaims);
    claims.* = if (std.mem.eql(u8, token, "admin")) .{ .sub = "u1", .role = 10 } else .{ .sub = "u2", .role = 1 };
    return claims;
}

fn fakeControl(_: *anyopaque, presented: ?[]const u8, expected: []const u8) anyerror!void {
    if (expected.len == 0) return error.Unauthorized;
    const token = presented orelse return error.Unauthorized;
    if (!std.mem.eql(u8, token, expected)) return error.Unauthorized;
}

fn claimSub(claims: *const anyopaque) []const u8 {
    return @as(*const FakeClaims, @ptrCast(@alignCast(claims))).sub;
}

fn claimRole(claims: *const anyopaque) i64 {
    return @as(*const FakeClaims, @ptrCast(@alignCast(claims))).role;
}

const FakeClaims = struct { sub: []const u8, role: i64 };
const test_allocator = std.testing.allocator;

fn noopHandler(a: std.mem.Allocator, _: *const route.Request, _: *const route.PathParams) !route.Response {
    return .{ .status = 200, .content_type = "application/json", .body = try route.jsonify(a, .{ .ok = true }) };
}

const public_routes = [_]route.Route{
    .{ .method = .post, .path = "/api/user/login", .handler = noopHandler, .meta = route.access.public },
};
const user_routes = [_]route.Route{
    .{ .method = .get, .path = "/api/user/self", .handler = noopHandler, .meta = route.access.user },
};
const admin_routes = [_]route.Route{
    .{ .method = .get, .path = "/api/channel", .handler = noopHandler, .meta = route.access.admin },
};
const control_routes = [_]route.Route{
    .{ .method = .get, .path = "/api/gateway/catalog", .handler = noopHandler, .meta = route.access.control },
};

const test_policy = Auth{
    .context = undefined,
    .verify_access = fakeVerify,
    .control_authorize = fakeControl,
    .claim_sub = claimSub,
    .claim_role = claimRole,
};

fn buildTestAssembly(a: std.mem.Allocator) !Assembly {
    const router = try a.create(route.Router);
    errdefer a.destroy(router);
    router.* = try route.Router.init(a, &test_groups);
    return .{ .router = router };
}

fn routeAccess(assembly: *const Assembly, method: route.Method, path: []const u8) ?route.Access {
    const matched = assembly.router.match(method, path) orelse return null;
    return route.accessFromMeta(matched.route.meta) catch null;
}

test "管线在无存储时返回 404" {
    var arena = std.heap.ArenaAllocator.init(test_allocator);
    defer arena.deinit();
    const assembly = try buildTestAssembly(arena.allocator());
    var req = Request{ .method = .get, .path = "/api/channel" };
    const res = try run(arena.allocator(), &req, null, &assembly);
    try std.testing.expectEqual(@as(u16, 404), res.status);
}

test "未知路由返回 not_found 信封" {
    var arena = std.heap.ArenaAllocator.init(test_allocator);
    defer arena.deinit();
    const assembly = try buildTestAssembly(arena.allocator());
    var req = Request{ .method = .get, .path = "/api/nope" };
    const res = try run(arena.allocator(), &req, null, &assembly);
    try std.testing.expectEqual(@as(u16, 404), res.status);
    try std.testing.expect(std.mem.indexOf(u8, res.body, "\"not_found\"") != null);
}

test "路由访问级别来自域路由表" {
    var arena = std.heap.ArenaAllocator.init(test_allocator);
    defer arena.deinit();
    const assembly = try buildTestAssembly(arena.allocator());
    try std.testing.expectEqual(route.Access.admin, routeAccess(&assembly, .get, "/api/channel").?);
    try std.testing.expectEqual(route.Access.user, routeAccess(&assembly, .get, "/api/user/self").?);
    try std.testing.expectEqual(route.Access.public, routeAccess(&assembly, .post, "/api/user/login").?);
    try std.testing.expect(assembly.router.match(.get, "/api/nope") == null);
}

test "请求头查找不区分大小写" {
    const req = Request{
        .method = .get,
        .path = "/",
        .headers = &.{.{ .name = "Content-Type", .value = "application/json" }},
    };
    try std.testing.expectEqualStrings("application/json", req.header("content-type").?);
    try std.testing.expect(req.header("accept") == null);
}

test "认证步骤区分公开、用户、管理员与控制面访问" {
    var arena = std.heap.ArenaAllocator.init(test_allocator);
    defer arena.deinit();
    const a = arena.allocator();
    const assembly = try buildTestAssembly(a);

    var anon = Request{ .method = .post, .path = "/api/user/login" };
    try std.testing.expect((try authStep(a, &anon, &assembly)) == null);

    var missing = Request{ .method = .get, .path = "/api/user/self" };
    try std.testing.expectEqual(@as(u16, 401), (try authStep(a, &missing, &assembly)).?.status);

    const user_headers = [_]Request.Header{.{ .name = "authorization", .value = "Bearer user" }};
    var as_user = Request{ .method = .get, .path = "/api/user/self", .headers = &user_headers };
    try std.testing.expect((try authStep(a, &as_user, &assembly)) == null);

    var as_user_admin = Request{ .method = .get, .path = "/api/channel", .headers = &user_headers };
    try std.testing.expectEqual(@as(u16, 403), (try authStep(a, &as_user_admin, &assembly)).?.status);

    const admin_headers = [_]Request.Header{.{ .name = "authorization", .value = "Bearer admin" }};
    var as_admin = Request{ .method = .get, .path = "/api/channel", .headers = &admin_headers };
    try std.testing.expect((try authStep(a, &as_admin, &assembly)) == null);
}

test "控制面路由使用注入策略且缺省时拒绝" {
    var arena = std.heap.ArenaAllocator.init(test_allocator);
    defer arena.deinit();
    const a = arena.allocator();
    const assembly = try buildTestAssembly(a);

    var missing = Request{ .method = .get, .path = "/api/gateway/catalog", .control_token = "expected" };
    try std.testing.expectEqual(@as(u16, 401), (try authStep(a, &missing, &assembly)).?.status);

    const wrong_headers = [_]Request.Header{.{ .name = "X-Gateway-Control-Token", .value = "wrong" }};
    var wrong = Request{ .method = .get, .path = "/api/gateway/catalog", .headers = &wrong_headers, .control_token = "expected" };
    try std.testing.expectEqual(@as(u16, 401), (try authStep(a, &wrong, &assembly)).?.status);

    const valid_headers = [_]Request.Header{.{ .name = "X-Gateway-Control-Token", .value = "expected" }};
    var valid = Request{ .method = .get, .path = "/api/gateway/catalog", .headers = &valid_headers, .control_token = "expected" };
    try std.testing.expect((try authStep(a, &valid, &assembly)) == null);

    valid.control_token = "";
    try std.testing.expectEqual(@as(u16, 401), (try authStep(a, &valid, &assembly)).?.status);
}
