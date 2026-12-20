const std = @import("std");
const runtime_mod = @import("runtime.zig");
const route = @import("route");
const dto = @import("dto.zig");
const harness_runtime = @import("harness_runtime");
const stream_mod = @import("stream.zig");
const extension = @import("extension.zig");

const FakeSession = struct {
    allocator: std.mem.Allocator,
    model: harness_runtime.Model = undefined,

    fn request(context: *anyopaque, allocator: std.mem.Allocator, value: harness_runtime.Model.Request) harness_runtime.Model.CallError!harness_runtime.Model.Response {
        _ = context;
        _ = value;
        // 一次响应同时给出最终报告和 complete_task，使 turn 直接 completed。
        const calls = [_]harness_runtime.Tool.Call{.{ .id = "complete", .name = harness_runtime.complete_task_name, .arguments = "{}" }};
        return (harness_runtime.Model.Response{ .text = "done report", .tool_calls = &calls }).deepDupe(allocator) catch return error.OutOfMemory;
    }

    fn cancel(_: *anyopaque) void {}
    fn deinit(context: *anyopaque) void {
        const self: *FakeSession = @ptrCast(@alignCast(context));
        const allocator = self.allocator;
        allocator.destroy(self);
    }
};

fn createFakeSession(context: *anyopaque, allocator: std.mem.Allocator, io: std.Io, config: harness_runtime.types.RequestConfig) anyerror!harness_runtime.types.ModelSession {
    _ = context;
    _ = io;
    _ = config;
    const session = try allocator.create(FakeSession);
    session.* = .{ .allocator = allocator };
    session.model = .{ .context = session, .request_fn = FakeSession.request };
    return .{ .context = session, .model = session.model, .cancel_fn = FakeSession.cancel, .deinit_fn = FakeSession.deinit };
}

fn fakeFactory() harness_runtime.types.ModelFactory {
    return .{ .context = undefined, .create_fn = createFakeSession };
}

fn tempDbPath(tmp: *std.testing.TmpDir) ![]u8 {
    return std.fs.path.resolve(std.testing.allocator, &.{ std.testing.TmpDir.parent_dir_path, tmp.sub_path[0..], "sessions.db" });
}

fn makeRuntime(path: []const u8, owner_key: []const u8) !runtime_mod.Runtime {
    return runtime_mod.Runtime.init(std.testing.allocator, std.testing.io, .{
        .database_path = path,
        .cwd = "/tmp",
        .model_factory = fakeFactory(),
    }, owner_key);
}

const Call = struct {
    method: route.Method = .post,
    path: []const u8,
    body: []const u8 = "",
    user_key: ?[]const u8 = "local",
    role: ?i64 = 100,
};

fn call(a: std.mem.Allocator, runtime: *runtime_mod.Runtime, request: Call) !route.Response {
    var ctx = route.HandlerContext{
        .store = @ptrCast(runtime),
        .app_context = @ptrCast(runtime),
        .user_key = request.user_key,
        .user_role = request.role,
    };
    const req = route.Request{ .method = request.method, .path = request.path, .body = request.body, .context = &ctx };
    // 直接调用 router 匹配后的 handler，验证参数/访问契约。
    const router = try a.create(route.Router);
    router.* = try route.Router.init(a, &.{&extension.routes});
    const matched = router.match(req.method, req.path) orelse return .{ .status = 404 };
    return matched.route.handler(a, &req, &matched.params);
}

fn parseJson(a: std.mem.Allocator, text: []const u8) !std.json.Value {
    return (try std.json.parseFromSlice(std.json.Value, a, text, .{})).value;
}

test "Harness 状态与会话 CRUD 路由" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    var runtime = try makeRuntime(path, "");
    defer runtime.deinit();

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const status = try call(a, &runtime, .{ .method = .get, .path = "/api/harness/status" });
    try std.testing.expectEqual(@as(u16, 200), status.status);
    const status_value = try parseJson(a, status.body);
    try std.testing.expect(status_value.object.get("enabled").?.bool);
    try std.testing.expect(status_value.object.get("connected").?.bool);
    try std.testing.expect(std.meta.activeTag(status_value.object.get("session_id").?) == .null);

    const created = try call(a, &runtime, .{ .path = "/api/harness/session", .body = "{\"title\":\"first\"}" });
    try std.testing.expectEqual(@as(u16, 200), created.status);
    const created_value = try parseJson(a, created.body);
    const session_id = created_value.object.get("session_id").?.string;
    try std.testing.expectEqualStrings("1", session_id);
    try std.testing.expectEqualStrings("/tmp", created_value.object.get("cwd").?.string);

    const renamed_body = try std.fmt.allocPrint(a, "{{\"session_id\":\"{s}\",\"title\":\"renamed\"}}", .{session_id});
    const renamed = try call(a, &runtime, .{ .path = "/api/harness/session/rename", .body = renamed_body });
    try std.testing.expectEqual(@as(u16, 200), renamed.status);

    const listed = try call(a, &runtime, .{ .method = .get, .path = "/api/harness/sessions" });
    try std.testing.expectEqual(@as(u16, 200), listed.status);
    const listed_value = try parseJson(a, listed.body);
    const sessions = listed_value.object.get("sessions").?.array.items;
    try std.testing.expectEqual(@as(usize, 1), sessions.len);
    try std.testing.expectEqualStrings("renamed", sessions[0].object.get("title").?.string);
    try std.testing.expectEqualStrings("idle", sessions[0].object.get("status").?.string);

    const archived_body = try std.fmt.allocPrint(a, "{{\"session_id\":\"{s}\"}}", .{session_id});
    const archived = try call(a, &runtime, .{ .path = "/api/harness/session/archive", .body = archived_body });
    try std.testing.expectEqual(@as(u16, 200), archived.status);

    const listed_again = try parseJson(a, (try call(a, &runtime, .{ .method = .get, .path = "/api/harness/sessions" })).body);
    try std.testing.expectEqualStrings("archived", listed_again.object.get("sessions").?.array.items[0].object.get("status").?.string);

    const deleted = try call(a, &runtime, .{ .path = "/api/harness/session/delete", .body = archived_body });
    try std.testing.expectEqual(@as(u16, 200), deleted.status);
    const empty = try parseJson(a, (try call(a, &runtime, .{ .method = .get, .path = "/api/harness/sessions" })).body);
    try std.testing.expectEqual(@as(usize, 0), empty.object.get("sessions").?.array.items.len);
}

test "Harness 路由拒绝非法输入与未知会话" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    var runtime = try makeRuntime(path, "");
    defer runtime.deinit();

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const bad_json = try call(a, &runtime, .{ .path = "/api/harness/session", .body = "{" });
    try std.testing.expectEqual(@as(u16, 400), bad_json.status);

    const bad_id = try call(a, &runtime, .{ .path = "/api/harness/session/rename", .body = "{\"session_id\":\"abc\",\"title\":\"x\"}" });
    try std.testing.expectEqual(@as(u16, 404), bad_id.status);

    const unknown = try call(a, &runtime, .{ .path = "/api/harness/session/delete", .body = "{\"session_id\":\"999\"}" });
    try std.testing.expectEqual(@as(u16, 404), unknown.status);

    const bad_path = try call(a, &runtime, .{ .path = "/api/harness/session", .body = "{\"cwd\":\"relative\"}" });
    try std.testing.expectEqual(@as(u16, 400), bad_path.status);

    const bad_thinking = try call(a, &runtime, .{ .path = "/api/harness/session/history", .body = "{\"session_id\":\"999\"}" });
    try std.testing.expectEqual(@as(u16, 404), bad_thinking.status);
}

test "Harness 私有实例 owner_key 与管理员身份边界" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    var runtime = try makeRuntime(path, "owner");
    defer runtime.deinit();

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const forbidden = try call(a, &runtime, .{ .method = .get, .path = "/api/harness/status", .user_key = "someone", .role = 100 });
    try std.testing.expectEqual(@as(u16, 403), forbidden.status);
    const allowed = try call(a, &runtime, .{ .method = .get, .path = "/api/harness/status", .user_key = "owner", .role = 1 });
    try std.testing.expectEqual(@as(u16, 200), allowed.status);

    // owner_key 为空时按管理员角色放行，普通用户被拒。
    var open_runtime = try makeRuntime(path, "");
    defer open_runtime.deinit();
    const low_role = try call(a, &open_runtime, .{ .method = .get, .path = "/api/harness/status", .user_key = "u", .role = 1 });
    try std.testing.expectEqual(@as(u16, 403), low_role.status);
    const admin_role = try call(a, &open_runtime, .{ .method = .get, .path = "/api/harness/status", .user_key = "u", .role = 10 });
    try std.testing.expectEqual(@as(u16, 200), admin_role.status);
}

test "Harness 目录与工作区路由" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const process_cwd = try std.process.currentPathAlloc(std.testing.io, std.testing.allocator);
    defer std.testing.allocator.free(process_cwd);
    const base = try std.fs.path.resolveAlloc(std.testing.allocator, &.{ process_cwd, std.testing.TmpDir.parent_dir_path, &tmp.sub_path });
    defer std.testing.allocator.free(base);
    try tmp.dir.createDirPath(std.testing.io, "alpha");
    try tmp.dir.createDirPath(std.testing.io, "beta");
    const base_input = try std.fmt.allocPrint(std.testing.allocator, "{{\"path\":\"{s}\"}}", .{base});
    defer std.testing.allocator.free(base_input);

    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    var runtime = try makeRuntime(path, "");
    // 让目录列表从临时目录开始，避免扫描宿主 home。
    const old_home = runtime.host.home_dir;
    runtime.host.home_dir = try std.testing.allocator.dupe(u8, base);
    std.testing.allocator.free(old_home);
    defer runtime.deinit();

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const dirs = try call(a, &runtime, .{ .path = "/api/harness/dirs", .body = base_input });
    try std.testing.expectEqual(@as(u16, 200), dirs.status);
    const dirs_value = try parseJson(a, dirs.body);
    try std.testing.expectEqualStrings(base, dirs_value.object.get("path").?.string);
    const entries = dirs_value.object.get("dirs").?.array.items;
    var names: [2]?[]const u8 = .{ null, null };
    for (entries, 0..) |entry, index| {
        if (index < 2) names[index] = entry.object.get("name").?.string;
    }
    try std.testing.expect(names[0] != null and names[1] != null);

    const workspace_body = try std.fmt.allocPrint(a, "{{\"path\":\"{s}\",\"title\":\"Project\"}}", .{base});
    const workspace = try call(a, &runtime, .{ .path = "/api/harness/workspaces", .body = workspace_body });
    try std.testing.expectEqual(@as(u16, 200), workspace.status);
    const workspace_value = try parseJson(a, workspace.body);
    try std.testing.expectEqualStrings("Project", workspace_value.object.get("title").?.string);

    const list = try parseJson(a, (try call(a, &runtime, .{ .method = .get, .path = "/api/harness/workspaces" })).body);
    try std.testing.expectEqual(@as(usize, 1), list.object.get("workspaces").?.array.items.len);
}

test "PromptStream 推送完整事件序列并以 done 收尾" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    var runtime = try makeRuntime(path, "");
    defer runtime.deinit();

    const id = try runtime.host.createSession("/tmp", "stream");
    var session_id_buf: [32]u8 = undefined;
    const session_id = try std.fmt.bufPrint(&session_id_buf, "{d}", .{id});

    const stream = try stream_mod.PromptStream.create(&runtime, session_id, null, "hello", "gpt-x", "low", 0);
    defer stream.deinit();

    var lines: std.ArrayList([]u8) = .empty;
    defer {
        for (lines.items) |line| std.testing.allocator.free(line);
        lines.deinit(std.testing.allocator);
    }
    while (try stream.next()) |line| {
        try lines.append(std.testing.allocator, try std.testing.allocator.dupe(u8, line));
    }
    try std.testing.expect(lines.items.len >= 2);

    var saw_done = false;
    var saw_final = false;
    for (lines.items) |line| {
        const parsed = try std.json.parseFromSlice(std.json.Value, std.testing.allocator, line, .{});
        defer parsed.deinit();
        const kind = parsed.value.object.get("type").?.string;
        if (std.mem.eql(u8, kind, "final")) saw_final = true;
        if (std.mem.eql(u8, kind, "done")) {
            saw_done = true;
            try std.testing.expectEqualStrings("end_turn", parsed.value.object.get("stop_reason").?.string);
        }
    }
    try std.testing.expect(saw_final);
    try std.testing.expect(saw_done);

    // 同一会话的第二条流在收尾前被拒绝。
    const second = stream_mod.PromptStream.create(&runtime, session_id, null, "again", "gpt-x", "off", 0);
    try std.testing.expectError(error.Busy, second);
}

test "PromptStream 取消运行中的 turn" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    var runtime = try makeRuntime(path, "");
    defer runtime.deinit();

    const id = try runtime.host.createSession("/tmp", "cancel");
    var session_id_buf: [32]u8 = undefined;
    const session_id = try std.fmt.bufPrint(&session_id_buf, "{d}", .{id});

    const stream = try stream_mod.PromptStream.create(&runtime, session_id, null, "hello", "gpt-x", "off", 0);
    defer stream.deinit();
    // 立即取消：请求可能已结束，但 run/cancel 路径必须安全。
    runtime.cancel(session_id) catch {};
    stream.requestCancel();
    while (try stream.next()) |_| {}
}

fn collectStream(stream: *stream_mod.PromptStream, allocator: std.mem.Allocator, out: *std.ArrayList([]u8)) !void {
    while (try stream.next()) |line| {
        try out.append(allocator, try allocator.dupe(u8, line));
    }
}

test "Harness prompt 路由返回 NDJSON 流并落盘历史，cancel 结束流" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    var runtime = try makeRuntime(path, "");
    defer runtime.deinit();

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const created = try parseJson(a, (try call(a, &runtime, .{ .path = "/api/harness/session", .body = "{}" })).body);
    const session_id = created.object.get("session_id").?.string;

    const prompt_body = try std.fmt.allocPrint(a, "{{\"session_id\":\"{s}\",\"text\":\"hello\",\"model\":\"gpt-x\",\"thinking\":\"low\"}}", .{session_id});
    const response = try call(a, &runtime, .{ .path = "/api/harness/prompt", .body = prompt_body });
    try std.testing.expectEqual(@as(u16, 200), response.status);
    const stream = response.stream orelse return error.MissingStream;
    const prompt_stream: *stream_mod.PromptStream = @ptrCast(@alignCast(stream.context));

    var lines: std.ArrayList([]u8) = .empty;
    try collectStream(prompt_stream, a, &lines);
    // 事件以 done(end_turn) 收尾。
    var saw_done = false;
    for (lines.items) |line| {
        const parsed = try parseJson(a, line);
        if (std.mem.eql(u8, parsed.object.get("type").?.string, "done")) {
            saw_done = true;
            try std.testing.expectEqualStrings("end_turn", parsed.object.get("stop_reason").?.string);
        }
    }
    try std.testing.expect(saw_done);
    // 流必须在传输层释放（deinit）后从运行表移除。
    stream.deinit_fn(stream.context);

    // 历史包含本轮输入与最终报告。
    const history_body = try std.fmt.allocPrint(a, "{{\"session_id\":\"{s}\"}}", .{session_id});
    const history = try parseJson(a, (try call(a, &runtime, .{ .path = "/api/harness/session/history", .body = history_body })).body);
    const messages = history.object.get("messages").?.array.items;
    var saw_input = false;
    var saw_final = false;
    for (messages) |message| {
        const kind = message.object.get("kind").?.string;
        if (std.mem.eql(u8, kind, "input")) saw_input = true;
        if (std.mem.eql(u8, kind, "final")) saw_final = true;
    }
    try std.testing.expect(saw_input);
    try std.testing.expect(saw_final);

    // 不存在的会话：prompt 返回 404。
    const missing = try call(a, &runtime, .{ .path = "/api/harness/prompt", .body = "{\"session_id\":\"999\",\"text\":\"hi\",\"model\":\"gpt-x\"}" });
    try std.testing.expectEqual(@as(u16, 404), missing.status);

    // cancel 幂等：没有运行中的流也返回 204（不暴露会话是否存在）。
    const cancel_missing = try call(a, &runtime, .{ .path = "/api/harness/cancel", .body = "{\"session_id\":\"999\"}" });
    try std.testing.expectEqual(@as(u16, 204), cancel_missing.status);
    const cancel_body = try std.fmt.allocPrint(a, "{{\"session_id\":\"{s}\"}}", .{session_id});
    const cancelled = try call(a, &runtime, .{ .path = "/api/harness/cancel", .body = cancel_body });
    try std.testing.expectEqual(@as(u16, 204), cancelled.status);
}

test "Harness prompt 缺少模型时返回模型必需错误" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try tempDbPath(&tmp);
    defer std.testing.allocator.free(path);
    // 用无模型工厂的运行时应答 400。
    var runtime = try runtime_mod.Runtime.init(std.testing.allocator, std.testing.io, .{
        .database_path = path,
        .cwd = "/tmp",
    }, "");
    defer runtime.deinit();

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    const created = try parseJson(a, (try call(a, &runtime, .{ .path = "/api/harness/session", .body = "{}" })).body);
    const session_id = created.object.get("session_id").?.string;
    const body = try std.fmt.allocPrint(a, "{{\"session_id\":\"{s}\",\"text\":\"hi\",\"model\":\"gpt-x\"}}", .{session_id});
    const response = try call(a, &runtime, .{ .path = "/api/harness/prompt", .body = body });
    try std.testing.expectEqual(@as(u16, 400), response.status);
    const parsed = try parseJson(a, response.body);
    try std.testing.expectEqualStrings("bad_request", parsed.object.get("code").?.string);
}
