const std = @import("std");
const harness_storage = @import("harness_storage");
const core = @import("core");
const harness_runtime = @import("harness_runtime");
const Host = harness_runtime.Runtime;

fn databasePath(tmp: *std.testing.TmpDir) ![]u8 {
    return std.fs.path.resolve(std.testing.allocator, &.{ std.testing.TmpDir.parent_dir_path, tmp.sub_path[0..], "sessions.db" });
}

fn openHost(path: []const u8) !*Host {
    return Host.init(std.testing.allocator, std.testing.io, .{ .database_path = path, .cwd = "/tmp" });
}

test "旧 schema 版本被拒绝，需删除库文件重建" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try databasePath(&tmp);
    defer std.testing.allocator.free(path);
    const before = try openHost(path);
    _ = try before.createSession("/tmp", "persisted");
    try before.storage.conn.setUserVersion(std.testing.allocator, 3);
    before.deinit();

    // 基线即最终结构：非当前版本不再就地升级，open 直接失败。
    try std.testing.expectError(error.DbSchemaMismatch, openHost(path));

    // 删除旧文件后，同一个路径重新建成当前版本。
    try std.Io.Dir.cwd().deleteFile(std.testing.io, path);
    const host = try openHost(path);
    defer host.deinit();
    try std.testing.expectEqual(@as(i64, 7), try host.storage.conn.userVersion(std.testing.allocator));
}

test "没给模型时不占用会话，非法路径在准入前拒绝" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try databasePath(&tmp);
    defer std.testing.allocator.free(path);
    const host = try openHost(path);
    defer host.deinit();
    const id = try host.createSession(null, null);
    try std.testing.expectError(error.ModelRequired, host.prompt(id, null, "hello", "", "", 0, .{}));
    try std.testing.expect(!host.status().active);
    try std.testing.expect(!host.isRunning(id));
    try std.testing.expectError(error.InvalidPath, host.createSession("relative/workdir", null));
}

test "Host 重开持久化会话历史与 user_version" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try databasePath(&tmp);
    defer std.testing.allocator.free(path);

    // 第一次打开：写入会话历史。
    {
        const host = try openHost(path);
        defer host.deinit();
        const session_id = try host.createSession("/tmp", "reopen-upgrade");
        try std.testing.expectEqual(@as(i64, 7), try host.storage.conn.userVersion(std.testing.allocator));
        const records = [_]core.harness_types.record.Record{
            .{ .id = 1, .parent_id = null, .turn_id = 1, .part = .{ .input = "hello" } },
            .{ .id = 2, .parent_id = 1, .turn_id = 1, .part = .{ .assistant = "persisted reply" } },
            .{ .id = 3, .parent_id = 2, .turn_id = 1, .part = .{ .turn_end = .completed } },
        };
        try host.storage.appendTurn(session_id, &records);
    }

    {
        const reopened = try openHost(path);
        defer reopened.deinit();
        var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
        defer arena.deinit();
        const a = arena.allocator();
        try std.testing.expectEqual(@as(i64, 7), try reopened.storage.conn.userVersion(std.testing.allocator));
        const sessions = try reopened.listSessions(a, .{});
        defer harness_storage.Storage.freeSessions(a, sessions);
        try std.testing.expectEqual(@as(usize, 1), sessions.len);
        try std.testing.expectEqualStrings("reopen-upgrade", sessions[0].title.?);
        const history = try reopened.storage.loadHistory(sessions[0].id, std.testing.allocator);
        defer harness_storage.Storage.freeHistory(std.testing.allocator, history);
        try std.testing.expectEqual(@as(usize, 3), history.len);
        try std.testing.expectEqualStrings("hello", history[0].part.input);
        try std.testing.expectEqualStrings("persisted reply", history[1].part.assistant);
    }
}
