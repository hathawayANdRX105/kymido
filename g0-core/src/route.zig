//! route —— 路由条目与请求/响应契约。
//!
//! 每个业务域在自己的 `<domain>_service.zig` 里导出 `routes`：方法、路径、
//! handler 函数指针与访问级别。`apps/<product>/main.zig` 选择要挂载的路由
//! 表，交给 mi-http 的 `Router` 注册。本模块不保存路由集合，也不做分发，
//! 只定义访问级别、业务上下文和请求辅助函数。

const std = @import("std");
const core = @import("core");
const http_router = @import("http_router");
const db = @import("db");

/// HTTP 方法，与 mi-http 的路由器共用同一个枚举。
pub const Method = http_router.Method;

/// 一次匹配提取出的路径参数。
pub const PathParams = http_router.PathParams;

/// 产品入口交给 pipeline 的路由器。
pub const Router = http_router.Router;

/// 路由器的一条路由；`meta` 由本模块约定为 `Access`。
pub const Route = http_router.Route;

/// 路由器的匹配结果。
pub const RouteMatch = http_router.Match;

/// 某条路径允许的方法集合。
pub const MethodSet = http_router.MethodSet;

/// 传输层与业务层共享的请求头。
pub const Header = http_router.Header;

/// 路由器交给 handler 的请求。
pub const Request = http_router.Request;

/// 业务 handler。
pub const Handler = http_router.Handler;

/// 业务响应。
pub const Response = http_router.Response;

/// 通用流式响应体。
pub const Stream = http_router.Stream;

/// 访问级别。
pub const Access = enum(u32) { public, user, admin, control };

/// 路由条目的 `meta` 常量。路由器只看到 `u32`，认证步骤按 `Access` 解释。
pub const access = struct {
    /// 不需要 token。
    pub const public: u32 = @backingInt(Access.public);
    /// 任意已认证用户。
    pub const user: u32 = @backingInt(Access.user);
    /// root 用户。
    pub const admin: u32 = @backingInt(Access.admin);
    /// 数据面控制令牌。
    pub const control: u32 = @backingInt(Access.control);
};

/// 把路由条目的 `meta` 还原为访问级别；未知值返回错误。
pub fn accessFromMeta(meta: u32) error{InvalidAccess}!Access {
    return switch (meta) {
        access.public => .public,
        access.user => .user,
        access.admin => .admin,
        access.control => .control,
        else => error.InvalidAccess,
    };
}

/// 业务 handler 需要、但不属于 HTTP 路由的进程级上下文。
pub const HandlerContext = struct {
    /// 进程级数据库运行时。
    store: *anyopaque,
    /// 进程配置。
    cfg: ?*const anyopaque = null,
    /// 已校验的 claims。
    claims: ?*anyopaque = null,
    user_key: ?[]const u8 = null,
    user_role: ?i64 = null,
    /// 产品级上下文，例如 harness runtime。
    app_context: ?*anyopaque = null,
    /// JWT 签名密钥。
    jwt_secret: []const u8 = "",
    /// 数据面控制令牌。
    control_token: []const u8 = "",
};

/// 取本次请求的业务上下文。pipeline 保证它非空。
pub fn context(req: *const Request) *HandlerContext {
    return @ptrCast(@alignCast(req.context.?));
}

/// 把请求上下文里的数据库运行时还原为具体类型。
///
/// 对齐不变量由 pipeline 保证：写入方总是放入正确对齐的 Store 指针。
pub fn storeAs(req: *const Request, comptime Store: type) *Store {
    return @ptrCast(@alignCast(context(req).store));
}

/// 统一的错误信封；管线在认证/路由早期也复用。
/// 只依赖 `core.Code`，因此 route 不必知道 dto（线上形状在 integrations）。
pub const ErrorBody = struct { code: core.Code, message: []const u8 };

/// 统一的错误信封；管线在认证/路由早期也复用。
pub fn errorResponse(a: std.mem.Allocator, code: core.Code, message: []const u8) !Response {
    return .{
        .status = code.status(),
        .content_type = "application/json",
        .body = try jsonify(a, ErrorBody{ .code = code, .message = message }),
    };
}

/// 序列化进请求 arena；body 的生命周期恰好等于
/// 请求，与传输层的消费方式一致。
pub fn jsonify(a: std.mem.Allocator, value: anytype) ![]const u8 {
    return std.json.Stringify.valueAlloc(a, value, .{});
}

/// 404 信封。
pub fn notFound(a: std.mem.Allocator, message: []const u8) !Response {
    return .{
        .status = 404,
        .content_type = "application/json",
        .body = try jsonify(a, ErrorBody{ .code = .not_found, .message = message }),
    };
}

/// 400 信封。
pub fn badRequest(a: std.mem.Allocator, message: []const u8) !Response {
    return .{
        .status = 400,
        .content_type = "application/json",
        .body = try jsonify(a, ErrorBody{ .code = .bad_request, .message = message }),
    };
}

/// 归一化后的分页参数。解析规则归 db，避免两份实现漂移。
pub const PageQuery = db.PageQuery;

/// 分页条数上限。
pub const page_size_max = db.page_size_max;

/// 解析 page/size 查询参数。`size` 缺失时才接受遗留的 `page_size`。
pub fn pageQuery(a: std.mem.Allocator, req: *const Request, default_size: usize) !PageQuery {
    const page_raw = try queryParam(a, req.query, "page");
    const size_raw = try queryParam(a, req.query, "size");
    const legacy_size_raw = try queryParam(a, req.query, "page_size");
    return parsePageQuery(page_raw, size_raw, legacy_size_raw, default_size);
}

/// 纯解析逻辑，直接复用 db 的归一化规则。
pub fn parsePageQuery(
    page_raw: ?[]const u8,
    size_raw: ?[]const u8,
    legacy_size_raw: ?[]const u8,
    default_size: usize,
) PageQuery {
    return db.parsePageQuery(page_raw, size_raw, legacy_size_raw, default_size);
}

/// 取出 auth 步骤写入的 claims；缺失 = 未认证。
///
/// claims 在 Request 里是不透明指针；各域用 comptime 传入自己的 Claims 类型
/// （如 `api.user.service.Claims`）重新解释，route 因此不必反向依赖 api。
pub fn requireClaims(req: *const Request, comptime Claims: type) !Claims {
    const ptr = context(req).claims orelse return error.MissingClaims;
    return @as(*const Claims, @ptrCast(@alignCast(ptr))).*;
}

/// 取查询串里第一个同名参数的值，做百分号解码与 `+` 还原。
/// 参数名按 ASCII 原样比较；重复参数取第一个，不存在返回 null。
pub fn queryParam(a: std.mem.Allocator, query: []const u8, name: []const u8) !?[]const u8 {
    var it = std.mem.splitScalar(u8, query, '&');
    while (it.next()) |pair| {
        if (pair.len == 0) continue;
        const eq = std.mem.indexOfScalar(u8, pair, '=');
        const raw_name = if (eq) |i| pair[0..i] else pair;
        if (!std.mem.eql(u8, raw_name, name)) continue;
        const raw_value = if (eq) |i| pair[i + 1 ..] else "";
        return try decodeQueryComponent(a, raw_value);
    }
    return null;
}

/// 百分号解码：`%XX` 还原为字节、`+` 还原为空格；非法转义原样保留。
fn decodeQueryComponent(a: std.mem.Allocator, raw: []const u8) ![]const u8 {
    const out = try a.alloc(u8, raw.len);
    var n: usize = 0;
    var i: usize = 0;
    while (i < raw.len) {
        const ch = raw[i];
        if (ch == '+') {
            out[n] = ' ';
            n += 1;
        } else if (ch == '%' and i + 2 < raw.len) {
            const hi = std.fmt.charToDigit(raw[i + 1], 16) catch {
                out[n] = ch;
                n += 1;
                i += 1;
                continue;
            };
            const lo = std.fmt.charToDigit(raw[i + 2], 16) catch {
                out[n] = ch;
                n += 1;
                i += 1;
                continue;
            };
            out[n] = hi * 16 + lo;
            n += 1;
            i += 2;
        } else {
            out[n] = ch;
            n += 1;
        }
        i += 1;
    }
    return out[0..n];
}

test "accessFromMeta 只接受已知访问级别" {
    try std.testing.expectEqual(Access.public, try accessFromMeta(access.public));
    try std.testing.expectEqual(Access.user, try accessFromMeta(access.user));
    try std.testing.expectEqual(Access.admin, try accessFromMeta(access.admin));
    try std.testing.expectEqual(Access.control, try accessFromMeta(access.control));
    try std.testing.expectError(error.InvalidAccess, accessFromMeta(99));
}
