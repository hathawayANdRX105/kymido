//! Harness HTTP 路由把嵌入的 Host 投影成既有浏览器契约。
const std = @import("std");
const route = @import("route");
const dto = @import("dto");
const harness = @import("harness");
const access = @import("access.zig");
const model_config = @import("model_config.zig");
const views = @import("views.zig");

pub const discoverModels = model_config.discoverModels;

// ── 路由表 ────────────────────────────────────────────────
pub const routes = [_]route.Route{
    // 状态与会话
    .{ .method = .get, .path = "/api/harness/status", .handler = handleStatus, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session", .handler = handleSession, .meta = route.access.user },
    .{ .method = .get, .path = "/api/harness/sessions", .handler = handleSessions, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/rename", .handler = handleRename, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/archive", .handler = handleArchive, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/unarchive", .handler = handleUnarchive, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/pin", .handler = handlePin, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/unpin", .handler = handleUnpin, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/delete", .handler = handleDelete, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/history", .handler = handleHistory, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/session/read", .handler = handleRead, .meta = route.access.user },

    // 工作区与目录
    .{ .method = .get, .path = "/api/harness/workspaces", .handler = handleWorkspaces, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/workspaces", .handler = handleWorkspaceCreate, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/dirs", .handler = handleDirectories, .meta = route.access.user },

    // 对话
    .{ .method = .post, .path = "/api/harness/prompt", .handler = handlePrompt, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/cancel", .handler = handleCancel, .meta = route.access.user },

    // 模型配置（handler 在 model_config.zig）
    .{ .method = .get, .path = "/api/harness/models", .handler = model_config.handleList, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/models", .handler = model_config.handleSave, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/models/select", .handler = model_config.handleSelect, .meta = route.access.user },
    .{ .method = .post, .path = "/api/harness/models/channel", .handler = model_config.handleChannelSave, .meta = route.access.user },
};

// ── 通用响应 ──────────────────────────────────────────────

fn json(a: std.mem.Allocator, value: anytype) !route.Response {
    return .{ .status = 200, .content_type = "application/json", .body = try route.jsonify(a, value) };
}

// ── 状态与会话 ────────────────────────────────────────────

fn handleStatus(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const status = runtime.host.status();
    return json(a, dto.HarnessStatusView{
        .enabled = true,
        .connected = true,
        .session_id = if (status.session_id) |id| try std.fmt.allocPrint(a, "{d}", .{id}) else null,
    });
}

fn handleSession(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessSessionCreateRequest, a, if (req.body.len == 0) "{}" else req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    const id = runtime.host.createSession(input.cwd, input.title) catch |err| return access.failure(a, err);
    return json(a, dto.HarnessSessionView{ .session_id = try std.fmt.allocPrint(a, "{d}", .{id}), .cwd = input.cwd orelse runtime.host.cwd });
}

fn handleSessions(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    return json(a, .{ .sessions = try views.sessions(a, runtime.io, runtime.host) });
}

fn handleRename(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessRenameRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    runtime.host.renameSession(try harness.parseSessionId(input.session_id), input.title) catch |err| return access.failure(a, err);
    return json(a, .{});
}

// ── 会话动作分发 ─────────────────────────────────────────
// 归档、置顶、删除、已读、历史共用同一份请求体解析，动作只决定调用哪个 Host 方法。

const SessionAction = enum { archive, unarchive, pin, unpin, delete, history, read };

fn sessionAction(a: std.mem.Allocator, req: *const route.Request, action: SessionAction) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessSessionRefRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    const id = harness.parseSessionId(input.session_id) catch |err| return access.failure(a, err);
    switch (action) {
        .archive => runtime.host.setArchived(id, true) catch |err| return access.failure(a, err),
        .unarchive => runtime.host.setArchived(id, false) catch |err| return access.failure(a, err),
        .pin => runtime.host.setPinned(id, true) catch |err| return access.failure(a, err),
        .unpin => runtime.host.setPinned(id, false) catch |err| return access.failure(a, err),
        .delete => runtime.host.deleteSession(id) catch |err| return access.failure(a, err),
        .read => runtime.host.acknowledgeSession(id) catch |err| return access.failure(a, err),
        .history => return json(a, .{ .messages = views.history(a, runtime.host, id) catch |err| return access.failure(a, err) }),
    }
    return json(a, .{});
}

fn handleArchive(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    return sessionAction(a, req, .archive);
}

fn handleUnarchive(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    return sessionAction(a, req, .unarchive);
}

fn handlePin(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    return sessionAction(a, req, .pin);
}

fn handleUnpin(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    return sessionAction(a, req, .unpin);
}

fn handleDelete(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    return sessionAction(a, req, .delete);
}

fn handleHistory(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    return sessionAction(a, req, .history);
}

fn handleRead(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    return sessionAction(a, req, .read);
}

// ── 工作区与目录 ──────────────────────────────────────────

fn handleWorkspaces(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    return json(a, .{ .workspaces = try views.workspaces(a, runtime.host) });
}

fn handleWorkspaceCreate(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessWorkspaceCreateRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    const workspace = runtime.host.ensureWorkspace(input.path, input.title) catch |err| return access.failure(a, err);
    defer runtime.allocator.free(workspace.path);
    defer runtime.allocator.free(workspace.title);
    return json(a, .{ .workspaceId = try std.fmt.allocPrint(a, "{d}", .{workspace.id}), .path = workspace.path, .title = workspace.title });
}

fn handleDirectories(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessWorkspaceDirsRequest, a, if (req.body.len == 0) "{}" else req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    return json(a, runtime.host.listDirectories(a, input.path) catch |err| return access.failure(a, err));
}

// ── 对话 ─────────────────────────────────────────────────

fn handlePrompt(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessPromptRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    const stream = harness.PromptStream.create(runtime, input.session_id, input.cwd, input.text, input.channel_key orelse "", input.model orelse "", input.thinking orelse "") catch |err| return access.failure(a, err);
    return .{ .status = 200, .content_type = "application/x-ndjson", .stream = .{ .context = stream, .next_fn = promptNext, .deinit_fn = promptDeinit } };
}

fn handleCancel(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessCancelRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    runtime.cancel(input.session_id) catch |err| return access.failure(a, err);
    return .{ .status = 204 };
}

// ── 提示流适配 ───────────────────────────────────────────

fn promptNext(context: *anyopaque) anyerror!?[]const u8 {
    const stream: *harness.PromptStream = @ptrCast(@alignCast(context));
    return stream.next();
}

fn promptDeinit(context: *anyopaque) void {
    const stream: *harness.PromptStream = @ptrCast(@alignCast(context));
    stream.deinit();
}
