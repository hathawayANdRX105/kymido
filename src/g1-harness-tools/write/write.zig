//! write 用文件 hash 校验全文或行块改写，再通过原子文件发布完整结果。

const std = @import("std");
const Tool = @import("../root.zig").Tool;
const utils = @import("../utils.zig");
const file_version = @import("../read/file_version.zig");
const line_range = @import("../read/line_range.zig");
const stream = @import("stream.zig");
const line_edit = @import("line_edit.zig");

var write_mutex: std.Io.Mutex = .init;

pub const tool: Tool = .{
    .name = "write",
    .description = "Create a text file, replace the whole file, or edit a range of lines. Example: " ++
        "{\"path\":\"note.txt\",\"content\":\"hello\\n\"} creates a file and missing parent directories. " ++
        "For an existing file, read it first and pass its file_hash as expected_hash. Omit both range " ++
        "fields to replace the whole file. " ++
        "{\"path\":\"note.txt\",\"start_line\":2,\"line_count\":2,\"content\":\"first\\nsecond\\nthird\",\"expected_hash\":\"<file_hash>\"} " ++
        "replaces two lines with three. Set line_count to 0 to insert before start_line. To append, use " ++
        "the total line count from read plus 1 as start_line and set line_count to 0. Copy content without " ++
        "read's line-number prefixes. Empty content deletes the selected lines or empties the whole file " ++
        "when no range is given. Range edits keep nearby line endings and the file's final newline state. " ++
        "Writes are atomic, and success returns a file_hash for the next edit. If the hash or range is stale, " ++
        "read again and retry. Files and content must be UTF-8 text without NUL bytes and stay within " ++
        "512 MiB. New-file writes fail if the destination exists. A symlink at the destination is refused, " ++
        "while parent-directory symlinks are followed. Use bash with a targeted command for binary files " ++
        "or data over the limit.",
    .risk = .write,
    .parameters = .{
        .properties = &.{
            .{ .name = "path", .kind = .string, .description = "Required path relative to the session working directory. A path using .. to leave it is rejected." },
            .{ .name = "content", .kind = .string, .description = "Required replacement text. Without range fields, replaces the whole file. In range mode, replaces the selected lines and may contain any number of lines. Empty text deletes the selected range." },
            .{ .name = "start_line", .kind = .integer, .description = "Optional first line, starting at 1. Requires an existing file. Omit it and line_count to replace the whole file." },
            .{ .name = "line_count", .kind = .integer, .description = "Optional nonnegative count. Requires start_line and defaults to 1. Zero inserts before start_line. For append, use total_lines+1 from read with zero. The range must fit in the file." },
            .{ .name = "expected_hash", .kind = .string, .description = "Required for an existing file. Use the 64-character file_hash from read or the last successful write. Omit when creating a new file." },
        },
        .required = &.{ "path", "content" },
    },
    .invoke_fn = invoke,
};

fn invoke(context: *anyopaque, allocator: std.mem.Allocator, call: Tool.Call, env: Tool.Env) Tool.Error!Tool.Result {
    _ = context;
    return execute(allocator, call, env) catch |err| file_version.failure(allocator, call, err);
}

fn execute(allocator: std.mem.Allocator, call: Tool.Call, env: Tool.Env) !Tool.Result {
    var args = try file_version.parseArgs(allocator, call);
    defer args.deinit();

    const path = args.string("path") orelse return error.InvalidArguments;
    const content = args.string("content") orelse return error.InvalidArguments;
    if (path.len == 0) return error.InvalidArguments;
    const range = try line_range.parse(args);
    const expected = try file_version.parseExpectedHash(args);
    try file_version.validateText(content);
    const resolved = try utils.resolveInCwd(allocator, env, path);
    defer allocator.free(resolved);
    const parent = std.fs.path.dirname(resolved) orelse return error.InvalidArguments;
    const basename = std.fs.path.basename(resolved);

    try write_mutex.lock(env.io);
    defer write_mutex.unlock(env.io);

    const parent_dir = std.Io.Dir.cwd().openDir(env.io, parent, .{}) catch |err| switch (err) {
        error.FileNotFound => missing_parent: {
            if (expected != null or range != null) return error.FileNotFound;
            try std.Io.Dir.cwd().createDirPath(env.io, parent);
            break :missing_parent try std.Io.Dir.cwd().openDir(env.io, parent, .{});
        },
        else => return err,
    };
    defer parent_dir.close(env.io);

    const path_stat: ?std.Io.File.Stat = parent_dir.statFile(env.io, basename, .{ .follow_symlinks = false }) catch |err| switch (err) {
        error.FileNotFound => null,
        else => return err,
    };
    if (path_stat) |stat| {
        if (stat.kind == .sym_link) return error.SymbolicLink;
        if (stat.kind != .file) return error.NotRegularFile;
        if (stat.size > file_version.max_file_bytes) return error.FileTooLarge;
    } else if (expected != null or range != null) {
        return error.FileNotFound;
    }

    var original_file: ?std.Io.File = null;
    defer if (original_file) |file| file.close(env.io);
    var original_identity: ?file_version.Identity = null;
    if (path_stat) |stat| {
        const file = try parent_dir.openFile(env.io, basename, .{ .follow_symlinks = false });
        const opened_stat = file.stat(env.io) catch |err| {
            file.close(env.io);
            return err;
        };
        const identity = file_version.identity(opened_stat);
        if (!file_version.sameIdentity(file_version.identity(stat), identity)) {
            file.close(env.io);
            return error.FileChanged;
        }
        original_file = file;
        original_identity = identity;
    }

    const expected_hash = if (original_file != null) expected orelse return error.HashRequired else null;
    const use_streaming = if (path_stat) |stat|
        stat.size > 4 * 1024 * 1024 or (range != null and content.len > 4 * 1024 * 1024)
    else
        false;
    var small_contents: ?[]u8 = null;
    defer if (small_contents) |bytes| allocator.free(bytes);
    var replacement: ?[]u8 = null;
    defer if (replacement) |bytes| allocator.free(bytes);
    var plan: ?stream.Plan = null;
    var info: stream.OutputInfo = undefined;

    if (original_file) |file| {
        const identity = original_identity.?;
        const size = path_stat.?.size;
        if (!use_streaming) {
            small_contents = try allocator.alloc(u8, @intCast(size));
            const read = try file.readPositionalAll(env.io, small_contents.?, 0);
            if (read != small_contents.?.len) return error.FileChanged;
            const after = try file.stat(env.io);
            if (!file_version.sameIdentity(identity, file_version.identity(after))) return error.FileChanged;
            try file_version.validateText(small_contents.?);
            if (!std.mem.eql(u8, &expected_hash.?, &file_version.hash(small_contents.?))) return error.HashMismatch;

            const final_contents = if (range) |selected| blk: {
                replacement = try line_edit.replace(allocator, small_contents.?, selected, content);
                break :blk replacement.?;
            } else content;
            info = .{ .byte_count = @intCast(final_contents.len), .digest = file_version.hash(final_contents) };
        } else {
            plan = try stream.scan(file, env.io, identity, size, range);
            if (!std.mem.eql(u8, &expected_hash.?, &plan.?.digest)) return error.HashMismatch;
        }
    } else {
        info = .{ .byte_count = @intCast(content.len), .digest = file_version.hash(content) };
    }

    var atomic_file = try parent_dir.createFileAtomic(env.io, basename, .{
        .permissions = if (path_stat) |stat| stat.permissions else .default_file,
        // 统一使用 rename 路径：Android 沙箱拒绝 link()，rename 可用。
        .replace = true,
    });
    defer atomic_file.deinit(env.io);

    if (original_file) |file| {
        if (!use_streaming) {
            const final_contents = replacement orelse content;
            try atomic_file.file.writeStreamingAll(env.io, final_contents);
        } else {
            info = try stream.transform(file, env.io, original_identity.?, path_stat.?.size, plan.?, content, expected_hash.?, atomic_file.file);
        }
        try atomic_file.file.setPermissions(env.io, path_stat.?.permissions);
    } else {
        try atomic_file.file.writeStreamingAll(env.io, content);
    }

    const output = try std.fmt.allocPrint(allocator, "wrote {d} bytes to {s}\nfile_hash: {s}", .{ info.byte_count, path, &info.digest });
    defer allocator.free(output);
    const success = try file_version.result(allocator, call, output, false);
    errdefer allocator.free(success.call_id);
    errdefer allocator.free(success.output);

    try commit(env.io, parent_dir, basename, expected, &atomic_file);
    return success;
}

fn commit(
    io: std.Io,
    dir: std.Io.Dir,
    basename: []const u8,
    expected: ?file_version.Hash,
    atomic_file: *std.Io.File.Atomic,
) !void {
    if (expected) |expected_hash| {
        const stat = dir.statFile(io, basename, .{ .follow_symlinks = false }) catch |err| switch (err) {
            error.FileNotFound => return error.FileChanged,
            else => return err,
        };
        if (stat.kind == .sym_link) return error.SymbolicLink;
        if (stat.kind != .file) return error.NotRegularFile;
        const current = try dir.openFile(io, basename, .{ .follow_symlinks = false });
        defer current.close(io);
        const identity = file_version.identity(try current.stat(io));
        if (!file_version.sameIdentity(file_version.identity(stat), identity)) return error.FileChanged;
        const digest = try stream.hashFile(current, io, identity);
        if (!std.mem.eql(u8, &expected_hash, &digest)) return error.HashMismatch;
        try atomic_file.replace(io);
    } else {
        const existing = dir.statFile(io, basename, .{ .follow_symlinks = false }) catch |err| switch (err) {
            error.FileNotFound => null,
            else => return err,
        };
        if (existing != null) return error.PathAlreadyExists;
        try atomic_file.replace(io);
    }
}

test "write：写入并补父目录，越界拒绝" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);

    const res = try tool.invoke(std.testing.allocator, .{ .id = "c1", .name = "write", .arguments = "{\"path\":\"sub/dir/b.txt\",\"content\":\"hi\"}" }, sandbox.env());
    defer std.testing.allocator.free(res.call_id);
    defer std.testing.allocator.free(res.output);
    try std.testing.expect(!res.failed);
    const expected = try std.fmt.allocPrint(std.testing.allocator, "wrote 2 bytes to sub/dir/b.txt\nfile_hash: {s}", .{file_version.hash("hi")});
    defer std.testing.allocator.free(expected);
    try std.testing.expectEqualStrings(expected, res.output);

    const written = try sandbox.tmp.dir.readFileAlloc(std.testing.io, "sub/dir/b.txt", std.testing.allocator, .unlimited);
    defer std.testing.allocator.free(written);
    try std.testing.expectEqualStrings("hi", written);

    const escape = try tool.invoke(std.testing.allocator, .{ .id = "c2", .name = "write", .arguments = "{\"path\":\"../x.txt\",\"content\":\"no\"}" }, sandbox.env());
    try utils.expectResult(std.testing.allocator, escape, "path is outside the session cwd", true);
}

const TestRequest = struct {
    path: []const u8,
    content: []const u8,
    // 全文测试省略范围，已有文件测试显式提供 hash。
    start_line: ?i64 = null,
    line_count: ?i64 = null,
    expected_hash: ?[]const u8 = null,
};

fn testRequest(allocator: std.mem.Allocator, env: Tool.Env, request: TestRequest) !Tool.Result {
    const arguments = try std.json.Stringify.valueAlloc(allocator, request, .{ .emit_null_optional_fields = false });
    defer allocator.free(arguments);
    return tool.invoke(allocator, .{ .id = "write-test", .name = "write", .arguments = arguments }, env);
}

fn expectFile(allocator: std.mem.Allocator, dir: std.Io.Dir, path: []const u8, expected: []const u8) !void {
    const contents = try dir.readFileAlloc(std.testing.io, path, allocator, .unlimited);
    defer allocator.free(contents);
    try std.testing.expectEqualStrings(expected, contents);
}

test "write：read 的 hash 支持单行块改写和全文覆盖，新 hash 可连续使用" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = "before\r\nold\r\nafter\r\n" });

    const read_result = try @import("../read/read.zig").tool.invoke(std.testing.allocator, .{
        .id = "read-first",
        .name = "read",
        .arguments = "{\"path\":\"text.txt\",\"start_line\":2}",
    }, sandbox.env());
    defer std.testing.allocator.free(read_result.call_id);
    defer std.testing.allocator.free(read_result.output);
    try std.testing.expect(!read_result.failed);
    const initial_hash = read_result.output["file_hash: ".len..][0..64];

    const changed = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "text.txt",
        .content = "甲\n乙\n",
        .start_line = 2,
        .expected_hash = initial_hash,
    });
    defer std.testing.allocator.free(changed.call_id);
    defer std.testing.allocator.free(changed.output);
    try std.testing.expect(!changed.failed);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", "before\r\n甲\r\n乙\r\nafter\r\n");

    const new_hash_offset = std.mem.indexOf(u8, changed.output, "file_hash: ").? + "file_hash: ".len;
    const new_hash = changed.output[new_hash_offset..][0..64];
    const overwritten = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "text.txt",
        .content = "verbatim\nfinal",
        .expected_hash = new_hash,
    });
    defer std.testing.allocator.free(overwritten.call_id);
    defer std.testing.allocator.free(overwritten.output);
    try std.testing.expect(!overwritten.failed);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", "verbatim\nfinal");
}

test "write：缺失过期或非法 hash 与越界范围保持原文" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    const before = "before\nkeep\n";
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = before });
    const digest = file_version.hash(before);
    const invalid_digest: file_version.Hash = @splat('z');
    const requests = [_]TestRequest{
        .{ .path = "text.txt", .content = "lost" },
        .{ .path = "text.txt", .content = "lost", .expected_hash = &file_version.hash("stale") },
        .{ .path = "text.txt", .content = "lost", .expected_hash = "bad" },
        .{ .path = "text.txt", .content = "lost", .expected_hash = &invalid_digest },
        .{ .path = "text.txt", .content = "lost", .start_line = 2, .line_count = 2, .expected_hash = &digest },
        .{ .path = "text.txt", .content = "lost", .start_line = 0, .expected_hash = &digest },
        .{ .path = "text.txt", .content = "lost", .line_count = 1, .expected_hash = &digest },
        .{ .path = "text.txt", .content = "lost", .start_line = 1, .line_count = -1, .expected_hash = &digest },
    };

    for (requests) |request| {
        const res = try testRequest(std.testing.allocator, sandbox.env(), request);
        defer std.testing.allocator.free(res.call_id);
        defer std.testing.allocator.free(res.output);
        try std.testing.expect(res.failed);
        try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", before);
    }
}

test "write：插入删除空文件以及无末尾换行保持行语义" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = "a\nb" });

    const inserted = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "text.txt",
        .content = "c\n",
        .start_line = 3,
        .line_count = 0,
        .expected_hash = &file_version.hash("a\nb"),
    });
    defer std.testing.allocator.free(inserted.call_id);
    defer std.testing.allocator.free(inserted.output);
    try std.testing.expect(!inserted.failed);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", "a\nb\nc");

    const deleted = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "text.txt",
        .content = "",
        .start_line = 2,
        .line_count = 2,
        .expected_hash = &file_version.hash("a\nb\nc"),
    });
    defer std.testing.allocator.free(deleted.call_id);
    defer std.testing.allocator.free(deleted.output);
    try std.testing.expect(!deleted.failed);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", "a");

    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "empty.txt", .data = "" });
    const empty = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "empty.txt",
        .content = "first",
        .start_line = 1,
        .line_count = 0,
        .expected_hash = &file_version.hash(""),
    });
    defer std.testing.allocator.free(empty.call_id);
    defer std.testing.allocator.free(empty.output);
    try std.testing.expect(!empty.failed);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "empty.txt", "first");
}

test "write：大文件范围改写按块复制并保留 CRLF 与跨块 UTF-8" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    const contents = try std.testing.allocator.alloc(u8, @intCast(4 * 1024 * 1024 + 256));
    defer std.testing.allocator.free(contents);
    for (contents, 0..) |*byte, index| {
        byte.* = switch (index % 12) {
            10 => '\r',
            11 => '\n',
            else => 'x',
        };
    }
    contents[64 * 1024 - 1] = 0xe7;
    contents[64 * 1024] = 0x95;
    contents[64 * 1024 + 1] = 0x8c;
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "large.txt", .data = contents });
    const before_hash = file_version.hash(contents);
    const expected = try line_edit.replace(std.testing.allocator, contents, .{ .start_line = 2, .line_count = 2 }, "甲\n乙");
    defer std.testing.allocator.free(expected);

    // 范围变换只依赖块缓冲，禁止分配与源文件等大的输出副本。
    const budget = try std.testing.allocator.alloc(u8, 256 * 1024);
    defer std.testing.allocator.free(budget);
    var bounded = std.heap.FixedBufferAllocator.init(budget);
    const res = try testRequest(bounded.allocator(), sandbox.env(), .{
        .path = "large.txt",
        .content = "甲\n乙",
        .start_line = 2,
        .line_count = 2,
        .expected_hash = &before_hash,
    });
    defer bounded.allocator().free(res.call_id);
    defer bounded.allocator().free(res.output);
    try std.testing.expect(!res.failed);

    const actual = try sandbox.tmp.dir.readFileAlloc(std.testing.io, "large.txt", std.testing.allocator, .unlimited);
    defer std.testing.allocator.free(actual);
    try std.testing.expectEqualStrings(expected, actual);

    const stale = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "large.txt",
        .content = "stale",
        .expected_hash = &before_hash,
    });
    try utils.expectResult(std.testing.allocator, stale, "file changed; read the target range again and retry with its file_hash", true);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "large.txt", expected);

    const tail_source = try std.testing.allocator.dupe(u8, contents);
    defer std.testing.allocator.free(tail_source);
    tail_source[tail_source.len - 1] = 'z';
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "large.txt", .data = tail_source });
    const tail_count = line_range.count(tail_source);
    const tail_hash = file_version.hash(tail_source);
    const after_delete = try line_edit.replace(std.testing.allocator, tail_source, .{ .start_line = tail_count, .line_count = 1 }, "");
    defer std.testing.allocator.free(after_delete);
    const deleted = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "large.txt",
        .content = "",
        .start_line = @intCast(tail_count),
        .line_count = 1,
        .expected_hash = &tail_hash,
    });
    try std.testing.expect(!deleted.failed);
    std.testing.allocator.free(deleted.call_id);
    std.testing.allocator.free(deleted.output);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "large.txt", after_delete);

    const append_hash = file_version.hash(after_delete);
    const append_line = line_range.count(after_delete) + 1;
    const after_append = try line_edit.replace(std.testing.allocator, after_delete, .{ .start_line = append_line, .line_count = 0 }, "tail");
    defer std.testing.allocator.free(after_append);
    const appended = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "large.txt",
        .content = "tail",
        .start_line = @intCast(append_line),
        .line_count = 0,
        .expected_hash = &append_hash,
    });
    try std.testing.expect(!appended.failed);
    std.testing.allocator.free(appended.call_id);
    std.testing.allocator.free(appended.output);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "large.txt", after_append);

    const final_hash = file_version.hash(after_append);
    const overwritten = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "large.txt",
        .content = "whole file",
        .expected_hash = &final_hash,
    });
    try std.testing.expect(!overwritten.failed);
    std.testing.allocator.free(overwritten.call_id);
    std.testing.allocator.free(overwritten.output);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "large.txt", "whole file");
}

test "write：小源文件的超大替换内容走流式原子路径" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "small.txt", .data = "old\n" });
    const content = try std.testing.allocator.alloc(u8, 4 * 1024 * 1024 + 1);
    defer std.testing.allocator.free(content);
    @memset(content, 'x');
    const digest = file_version.hash("old\n");
    const res = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "small.txt",
        .content = content,
        .start_line = 1,
        .expected_hash = &digest,
    });
    defer std.testing.allocator.free(res.call_id);
    defer std.testing.allocator.free(res.output);
    try std.testing.expect(!res.failed);

    const actual = try sandbox.tmp.dir.readFileAlloc(std.testing.io, "small.txt", std.testing.allocator, .unlimited);
    defer std.testing.allocator.free(actual);
    try std.testing.expectEqual(content.len + 1, actual.len);
    try std.testing.expectEqualStrings(content, actual[0..content.len]);
    try std.testing.expectEqual(@as(u8, '\n'), actual[actual.len - 1]);
}

test "write：原子替换保留权限且旧文件句柄仍读到完整旧版" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    const old = "old complete file\n";
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = old });
    const original = try sandbox.tmp.dir.openFile(std.testing.io, "text.txt", .{});
    defer original.close(std.testing.io);
    const permissions: std.Io.File.Permissions = .fromMode(0o751);
    try original.setPermissions(std.testing.io, permissions);

    const res = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "text.txt",
        .content = "new complete file\n",
        .expected_hash = &file_version.hash(old),
    });
    defer std.testing.allocator.free(res.call_id);
    defer std.testing.allocator.free(res.output);
    try std.testing.expect(!res.failed);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", "new complete file\n");

    var buffer: [128]u8 = undefined;
    var reader = original.reader(std.testing.io, &buffer);
    const old_contents = try reader.interface.allocRemaining(std.testing.allocator, .unlimited);
    defer std.testing.allocator.free(old_contents);
    try std.testing.expectEqualStrings(old, old_contents);
    const current_stat = try sandbox.tmp.dir.statFile(std.testing.io, "text.txt", .{});
    try std.testing.expectEqual(permissions.toMode(), current_stat.permissions.toMode() & 0o7777);
}

test "write：叶子符号链接及不存在文件的范围写被拒绝" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "target.txt", .data = "keep" });
    try sandbox.tmp.dir.symLink(std.testing.io, "target.txt", "link.txt", .{});
    const res = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "link.txt",
        .content = "lost",
        .expected_hash = &file_version.hash("keep"),
    });
    try utils.expectResult(std.testing.allocator, res, "write refuses a symbolic link at the destination path", true);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "target.txt", "keep");
    const link_stat = try sandbox.tmp.dir.statFile(std.testing.io, "link.txt", .{ .follow_symlinks = false });
    try std.testing.expectEqual(.sym_link, link_stat.kind);

    const missing = try testRequest(std.testing.allocator, sandbox.env(), .{
        .path = "missing.txt",
        .content = "new",
        .start_line = 1,
        .line_count = 0,
    });
    try utils.expectResult(std.testing.allocator, missing, "no such file", true);
}

test "write：提交前再校验外部变化，新建竞争不覆盖其他写入" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = "before" });
    var atomic_file = try sandbox.tmp.dir.createFileAtomic(std.testing.io, "text.txt", .{ .replace = true });
    defer atomic_file.deinit(std.testing.io);
    try atomic_file.file.writeStreamingAll(std.testing.io, "tool version");
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = "external version" });
    try std.testing.expectError(error.HashMismatch, commit(std.testing.io, sandbox.tmp.dir, "text.txt", file_version.hash("before"), &atomic_file));
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", "external version");

    var creation = try sandbox.tmp.dir.createFileAtomic(std.testing.io, "new.txt", .{});
    defer creation.deinit(std.testing.io);
    try creation.file.writeStreamingAll(std.testing.io, "tool version");
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "new.txt", .data = "created first" });
    try std.testing.expectError(error.PathAlreadyExists, commit(std.testing.io, sandbox.tmp.dir, "new.txt", null, &creation));
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "new.txt", "created first");
}

const ConcurrentWrite = struct {
    env: Tool.Env,
    request: TestRequest,
    gate: *std.Io.Event,
    // 工作线程异常与工具拒绝分别记录，join 后由主线程断言。
    failed: ?bool = null,

    fn run(self: *ConcurrentWrite) void {
        self.gate.waitUncancelable(self.env.io);
        const allocator = std.heap.page_allocator;
        const res = testRequest(allocator, self.env, self.request) catch return;
        defer allocator.free(res.call_id);
        defer allocator.free(res.output);
        self.failed = res.failed;
    }
};

test "write：两个同 hash 并发改写只有一个成功" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = "before" });
    const digest = file_version.hash("before");
    var gate: std.Io.Event = .unset;
    var first: ConcurrentWrite = .{
        .env = sandbox.env(),
        .request = .{ .path = "text.txt", .content = "first", .expected_hash = &digest },
        .gate = &gate,
    };
    var second: ConcurrentWrite = .{
        .env = sandbox.env(),
        .request = .{ .path = "text.txt", .content = "second", .expected_hash = &digest },
        .gate = &gate,
    };

    {
        const first_thread = try std.Thread.spawn(.{}, ConcurrentWrite.run, .{&first});
        defer first_thread.join();
        defer gate.set(std.testing.io);
        const second_thread = try std.Thread.spawn(.{}, ConcurrentWrite.run, .{&second});
        defer second_thread.join();
        gate.set(std.testing.io);
    }

    try std.testing.expect(first.failed != null and second.failed != null);
    try std.testing.expect(first.failed.? != second.failed.?);
    try expectFile(std.testing.allocator, sandbox.tmp.dir, "text.txt", if (first.failed.?) "second" else "first");
}

fn checkWriteAllocations(allocator: std.mem.Allocator, env: Tool.Env, arguments: []const u8) !void {
    const dir = std.Io.Dir.cwd();
    const resolved = try utils.resolveInCwd(std.testing.allocator, env, "text.txt");
    defer std.testing.allocator.free(resolved);
    try dir.writeFile(env.io, .{ .sub_path = resolved, .data = "before\nkeep\n" });

    const res = tool.invoke(allocator, .{ .id = "allocation", .name = "write", .arguments = arguments }, env) catch |err| {
        try expectFile(std.testing.allocator, dir, resolved, "before\nkeep\n");
        return err;
    };
    defer allocator.free(res.call_id);
    defer allocator.free(res.output);
    try std.testing.expect(!res.failed);
    try expectFile(std.testing.allocator, dir, resolved, "after\nkeep\n");
}

test "write：任意分配失败均保留原文，不出现已提交却报失败" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    const digest = file_version.hash("before\nkeep\n");
    const arguments = try std.json.Stringify.valueAlloc(std.testing.allocator, TestRequest{
        .path = "text.txt",
        .content = "after",
        .start_line = 1,
        .expected_hash = &digest,
    }, .{ .emit_null_optional_fields = false });
    defer std.testing.allocator.free(arguments);

    try std.testing.checkAllAllocationFailures(std.testing.allocator, checkWriteAllocations, .{ sandbox.env(), arguments });
}
