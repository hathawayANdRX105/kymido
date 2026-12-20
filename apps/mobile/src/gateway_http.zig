//! 网关响应到共享 HTTP 传输的投影。
//!
//! 单进程内嵌 handler 的响应投影。

const std = @import("std");
const assembly = @import("gateway_assembly");
const http_serve = @import("http_serve");

const Allocator = std.mem.Allocator;

/// 把 `http_serve.Request` 交给已装配网关，并把响应体的释放责任交给传输层。
pub fn handleGateway(
    a: Allocator,
    gateway: *assembly.Gateway,
    request: http_serve.Request,
) anyerror!http_serve.Response {
    const headers = try a.alloc(assembly.Header, request.headers.len);
    for (request.headers, 0..) |header, index| {
        headers[index] = .{ .name = header.name, .value = header.value };
    }

    var response = try gateway.router.dispatch(
        a,
        request.method,
        request.path,
        headers,
        request.body,
        request.peer,
    );

    const response_headers = try a.alloc(http_serve.Header, response.headers.len);
    for (response.headers, 0..) |header, index| {
        response_headers[index] = .{ .name = header.name, .value = header.value };
    }

    return .{
        .status = response.status,
        .headers = response_headers,
        .body = try mapBody(a, &response),
        .no_store = true,
    };
}

fn mapBody(a: Allocator, response: *assembly.Response) Allocator.Error!http_serve.Body {
    return switch (response.body) {
        .empty => .empty,
        .bytes => |bytes| .{ .bytes = bytes },
        .stream => |stream| blk: {
            const adapter = try a.create(StreamAdapter);
            adapter.* = .{ .inner = stream };
            // 释放责任转交给传输层流；清空源字段，避免重复关闭。
            response.body = .empty;
            break :blk .{ .stream = http_serve.ByteStream.from(StreamAdapter, adapter) };
        },
    };
}

const StreamAdapter = struct {
    inner: assembly.ByteStream,

    pub fn next(self: *StreamAdapter) anyerror!?[]const u8 {
        return self.inner.next();
    }

    pub fn deinit(self: *StreamAdapter) void {
        self.inner.deinit();
    }
};

/// 内嵌 gateway 的 HTTP handler 包装。
pub const GatewayHandler = struct {
    gateway: *assembly.Gateway,

    pub fn handle(self: *GatewayHandler, a: Allocator, request: http_serve.Request) anyerror!http_serve.Response {
        return handleGateway(a, self.gateway, request);
    }
};
