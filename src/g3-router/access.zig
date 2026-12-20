//! 产品提供的私有实例鉴权，不依赖服务端存储。
const std = @import("std");
const route = @import("route");
const runtime_mod = @import("runtime.zig");

pub fn runtime(req: *const route.Request) !*runtime_mod.Runtime {
    const context = route.context(req);
    const pointer = context.app_context orelse return error.Unavailable;
    const instance: *runtime_mod.Runtime = @ptrCast(@alignCast(pointer));
    const user_key = context.user_key orelse return error.Forbidden;
    if (instance.owner_key.len == 0) {
        if ((context.user_role orelse 0) < 10) return error.Forbidden;
    } else if (!std.mem.eql(u8, instance.owner_key, user_key)) return error.Forbidden;
    return instance;
}

pub fn failure(allocator: std.mem.Allocator, err: anyerror) !route.Response {
    const status: u16, const code: []const u8 = switch (err) {
        error.Forbidden => .{ 403, "forbidden" },
        error.Busy => .{ 409, "harness_busy" },
        error.Conflict, error.SessionNotArchived => .{ 409, "harness_conflict" },
        error.UnknownSession, error.SessionNotFound, error.AgentNotFound => .{ 404, "harness_unknown_session" },
        error.Unavailable => .{ 503, "harness_unavailable" },
        error.ProfileRequired, error.ModelRequired, error.InvalidEndpoint, error.InvalidProfile, error.InvalidModel, error.InvalidEfforts, error.InvalidThinking, error.InvalidCapability, error.MissingProfileKey, error.InvalidPath => .{ 400, "bad_request" },
        else => .{ 502, "harness_protocol_error" },
    };
    return .{ .status = status, .content_type = "application/json", .body = try route.jsonify(allocator, .{ .code = code, .message = @errorName(err) }) };
}
