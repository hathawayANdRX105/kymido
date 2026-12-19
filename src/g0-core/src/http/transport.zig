const std = @import("std");
const db_runtime = @import("db_runtime");
const route = @import("route");
const http_serve = @import("http_serve");
pub const pipeline = @import("pipeline.zig");

/// Application-owned state borrowed until serving and all connection workers finish.
pub const Options = struct {
    store: *db_runtime.Runtime,
    cfg: ?*const anyopaque = null,
    /// 产品注入的认证策略；业务包持有 JWT 与控制协议的正本。
    auth: pipeline.Auth,
    jwt_secret: []const u8,
    control_token: []const u8 = "",
    web_root: []const u8 = "",
    assembly: *const pipeline.Assembly,
};

/// 管理面的连接 worker 数。
///
/// 每条连接独占一个 worker 直到关闭，harness 的 SSE 流会长期占用
/// 一个 worker，因此不能吃 mi-http 的默认值（CPU 数，最高 16）：
/// 几条并行会话就会占满池并让其它请求收到 503。128 覆盖几十条
/// 并行会话并给普通 API 请求留出余量，按部署会话量调整。
const connection_workers: usize = 128;

/// Serves an already-bootstrapped application. Never opens a database or selects schema.
pub fn serve(a: std.mem.Allocator, io: std.Io, listen: []const u8, options: Options) !void {
    if (options.jwt_secret.len == 0) return error.JwtSecretRequired;
    var admin_plane = AdminPlane{ .io = io, .options = options };
    try http_serve.run(a, io, .{
        .listen = listen,
        .max_body_bytes = 16 * 1024,
        .workers = connection_workers,
        .handler = http_serve.Handler.from(AdminPlane, &admin_plane),
    });
}

/// 把一条管理请求投影到共享 API 管线。
pub fn handleAdmin(a: std.mem.Allocator, io: std.Io, request: http_serve.Request, options: Options) anyerror!http_serve.Response {
    if (!std.mem.startsWith(u8, request.path, "/api/") and
        (std.mem.eql(u8, request.method, "GET") or std.mem.eql(u8, request.method, "HEAD")))
    {
        if (try serveWeb(a, io, request, options.web_root)) |response| return response;
    }

    const active = options.store;

    const method = methodOf(request.method) orelse return .{
        .status = 405,
        .content_type = "application/json",
        .body = .{ .bytes = "{\"code\":\"bad_request\",\"message\":\"method not allowed\"}" },
    };

    const headers = try a.alloc(pipeline.Request.Header, request.headers.len);
    for (request.headers, 0..) |header, index| {
        headers[index] = .{ .name = header.name, .value = header.value };
    }

    var preq = pipeline.Request{
        .method = method,
        .path = request.path,
        .query = request.query,
        .headers = headers,
        .body = request.body,
        .auth = active,
        .cfg = options.cfg,
        .auth_policy = options.auth,
        .jwt_secret = options.jwt_secret,
        .control_token = options.control_token,
    };
    const pres = pipeline.run(a, &preq, active, options.assembly) catch |err| {
        const body500 = std.fmt.allocPrint(a, "{{\"code\":\"internal\",\"message\":\"{s}\"}}", .{@errorName(err)}) catch "{\"code\":\"internal\"}";
        return .{ .status = 500, .content_type = "application/json", .body = .{ .bytes = body500 } };
    };
    if (pres.stream) |source| {
        const adapter = try a.create(StreamAdapter);
        adapter.* = .{ .source = source };
        return .{
            .status = pres.status,
            .content_type = pres.content_type,
            .body = .{ .stream = http_serve.ByteStream.from(StreamAdapter, adapter) },
        };
    }

    return .{ .status = pres.status, .content_type = pres.content_type, .body = .{ .bytes = pres.body } };
}

/// 从 `web_root` 读取静态文件。路径逃逸与目录请求一律拒绝。
fn serveWeb(a: std.mem.Allocator, io: std.Io, request: http_serve.Request, web_root: []const u8) !?http_serve.Response {
    if (web_root.len == 0) return null;

    const relative = if (request.path.len == 0 or std.mem.eql(u8, request.path, "/"))
        "index.html"
    else
        std.mem.trim(u8, request.path, "/");
    if (std.mem.indexOf(u8, relative, "..") != null) return null;

    const full_path = try std.fs.path.join(a, &.{ web_root, relative });
    const body = std.Io.Dir.cwd().readFileAlloc(io, full_path, a, .limited(max_static_bytes)) catch |err| switch (err) {
        error.FileNotFound, error.IsDir, error.NotDir => return null,
        else => return err,
    };

    return .{
        .status = 200,
        .content_type = contentType(relative),
        .body = .{ .bytes = body },
    };
}

const max_static_bytes: usize = 16 * 1024 * 1024;

fn contentType(path: []const u8) []const u8 {
    const extension = std.fs.path.extension(path);
    if (std.mem.eql(u8, extension, ".html")) return "text/html; charset=utf-8";
    if (std.mem.eql(u8, extension, ".js")) return "text/javascript; charset=utf-8";
    if (std.mem.eql(u8, extension, ".css")) return "text/css; charset=utf-8";
    if (std.mem.eql(u8, extension, ".json")) return "application/json";
    if (std.mem.eql(u8, extension, ".svg")) return "image/svg+xml";
    if (std.mem.eql(u8, extension, ".png")) return "image/png";
    if (std.mem.eql(u8, extension, ".jpg") or std.mem.eql(u8, extension, ".jpeg")) return "image/jpeg";
    if (std.mem.eql(u8, extension, ".webp")) return "image/webp";
    if (std.mem.eql(u8, extension, ".woff2")) return "font/woff2";
    if (std.mem.eql(u8, extension, ".woff")) return "font/woff";
    if (std.mem.eql(u8, extension, ".ico")) return "image/x-icon";
    return "application/octet-stream";
}

const StreamAdapter = struct {
    source: route.Stream,

    pub fn next(self: *StreamAdapter) anyerror!?[]const u8 {
        return self.source.next_fn(self.source.context);
    }

    pub fn deinit(self: *StreamAdapter) void {
        self.source.deinit_fn(self.source.context);
    }
};

const AdminPlane = struct {
    io: std.Io,
    options: Options,

    pub fn handle(self: *AdminPlane, a: std.mem.Allocator, request: http_serve.Request) anyerror!http_serve.Response {
        return handleAdmin(a, self.io, request, self.options);
    }
};

fn methodOf(method: []const u8) ?route.Method {
    if (std.mem.eql(u8, method, "GET")) return .get;
    if (std.mem.eql(u8, method, "HEAD")) return .head;
    if (std.mem.eql(u8, method, "POST")) return .post;
    if (std.mem.eql(u8, method, "PUT")) return .put;
    if (std.mem.eql(u8, method, "PATCH")) return .patch;
    if (std.mem.eql(u8, method, "DELETE")) return .delete;
    if (std.mem.eql(u8, method, "OPTIONS")) return .options;
    return null;
}
