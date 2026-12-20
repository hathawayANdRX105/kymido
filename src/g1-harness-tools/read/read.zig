//! read 输出文件版本与带原始行号的连续文本块。

const std = @import("std");
const Tool = @import("../root.zig").Tool;
const utils = @import("../utils.zig");
const file_version = @import("file_version.zig");
const line_range = @import("line_range.zig");
const stream = @import("stream.zig");

pub const tool: Tool = .{
    .name = "read",
    .description = "Read a text file or selected lines. Use grep to find an unknown path or line, then read " ++
        "the surrounding text. Example: {\"path\":\"src/config.zig\"} reads the whole file. " ++
        "{\"path\":\"src/config.zig\",\"start_line\":24,\"line_count\":8} reads lines 24 through 31. " ++
        "Results include original line numbers and file_hash for write.expected_hash. If next_start_line " ++
        "appears, continue from it. For a bounded request, subtract returned lines from the requested " ++
        "count. To continue through EOF, use TOTAL-next_start_line+1 from the read result as line_count. " ++
        "Omit both range fields " ++
        "to read the whole file. With start_line set, line_count defaults to 1. A line_count requires " ++
        "start_line, and a count extending past EOF reads through EOF. Empty files are readable. If the file " ++
        "is binary, over 512 MiB, or has a line too large to return, use bash with a targeted command. " ++
        "If the file changes before an edit, read it again.",
    .risk = .read,
    .parameters = .{
        .properties = &.{
            .{ .name = "path", .kind = .string, .description = "Required path relative to the session working directory. A path using .. to leave it is rejected. Reads follow symlinks." },
            .{ .name = "start_line", .kind = .integer, .description = "Optional first line, starting at 1. Omit it and line_count to read the whole file. A start beyond EOF fails." },
            .{ .name = "line_count", .kind = .integer, .description = "Optional positive count. Requires start_line and defaults to 1. A count extending past EOF reads through EOF." },
        },
        .required = &.{"path"},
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
    if (path.len == 0) return error.InvalidArguments;
    const range = try line_range.parse(args);
    const request: stream.Request = if (range) |selected|
        .{ .start_line = @intCast(selected.start_line), .line_count = @intCast(selected.line_count), .allow_empty = false }
    else
        .{};
    const resolved = try utils.resolveInCwd(allocator, env, path);
    defer allocator.free(resolved);

    // 先检查路径类型，避免普通 FIFO 在 open 时等待写端。
    const path_stat = try std.Io.Dir.cwd().statFile(env.io, resolved, .{});
    if (path_stat.kind != .file) return error.NotRegularFile;
    if (path_stat.size > file_version.max_file_bytes) return error.FileTooLarge;

    const file = try std.Io.Dir.cwd().openFile(env.io, resolved, .{});
    defer file.close(env.io);
    const before = try file.stat(env.io);
    if (before.kind != .file) return error.NotRegularFile;
    if (before.size > file_version.max_file_bytes) return error.FileTooLarge;
    const identity = file_version.identity(before);
    if (!file_version.sameIdentity(file_version.identity(path_stat), identity)) return error.FileChanged;

    var page = if (before.size <= stream.small_file_limit)
        try readSmall(file, env.io, allocator, identity, before.size, request)
    else if (try stream.lookup(env.io, resolved, identity)) |metadata|
        try stream.renderCached(file, env.io, allocator, metadata, identity, before.size, request)
    else
        try stream.scanAndRemember(file, env.io, allocator, resolved, identity, before.size, request);
    defer page.deinit(allocator);

    var output: std.ArrayList(u8) = .empty;
    defer output.deinit(allocator);
    var header_buffer: [192]u8 = undefined;
    const first_line = if (page.returned_lines == 0) 0 else request.start_line;
    const last_line = if (page.returned_lines == 0) 0 else first_line + page.returned_lines - 1;
    const header = try std.fmt.bufPrint(&header_buffer, "file_hash: {s}\nlines: {d}-{d}/{d}\n", .{
        &page.digest,
        first_line,
        last_line,
        page.total_lines,
    });
    try output.appendSlice(allocator, header);
    if (page.next_start_line) |next| {
        var next_buffer: [48]u8 = undefined;
        const line = try std.fmt.bufPrint(&next_buffer, "next_start_line: {d}\n", .{next});
        try output.appendSlice(allocator, line);
    }
    try output.appendSlice(allocator, page.body);
    if (output.items.len > stream.max_output_bytes) return error.OutputTooLarge;
    return file_version.result(allocator, call, output.items, false);
}

fn readSmall(
    file: std.Io.File,
    io: std.Io,
    allocator: std.mem.Allocator,
    identity: file_version.Identity,
    size: u64,
    request: stream.Request,
) !stream.Page {
    const contents = try allocator.alloc(u8, @intCast(size));
    defer allocator.free(contents);
    const amount = try file.readPositionalAll(io, contents, 0);
    if (amount != contents.len) return error.FileChanged;
    const after = try file.stat(io);
    if (!file_version.sameIdentity(identity, file_version.identity(after))) return error.FileChanged;
    return stream.renderBuffer(allocator, contents, request);
}

test "read：返回全文 hash、完整物理行和受限路径错误" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "a.txt", .data = "hello\nworld\n" });

    const ok = try tool.invoke(std.testing.allocator, .{ .id = "c1", .name = "read", .arguments = "{\"path\":\"a.txt\"}" }, sandbox.env());
    defer std.testing.allocator.free(ok.call_id);
    defer std.testing.allocator.free(ok.output);
    try std.testing.expect(!ok.failed);
    const expected = try std.fmt.allocPrint(std.testing.allocator, "file_hash: {s}\nlines: 1-2/2\n1: hello\n2: world\n", .{file_version.hash("hello\nworld\n")});
    defer std.testing.allocator.free(expected);
    try std.testing.expectEqualStrings(expected, ok.output);

    const missing = try tool.invoke(std.testing.allocator, .{ .id = "c2", .name = "read", .arguments = "{\"path\":\"nope.txt\"}" }, sandbox.env());
    try utils.expectResult(std.testing.allocator, missing, "no such file", true);
    const escape = try tool.invoke(std.testing.allocator, .{ .id = "c3", .name = "read", .arguments = "{\"path\":\"../../etc/passwd\"}" }, sandbox.env());
    try utils.expectResult(std.testing.allocator, escape, "path is outside the session cwd", true);
}

test "read：范围分页保留行号、CRLF 和完整文件 hash" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    const contents = "甲\r\n乙\r\n丙";
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = contents });

    const requests = [_][]const u8{
        "{\"path\":\"text.txt\",\"start_line\":2}",
        "{\"path\":\"text.txt\",\"start_line\":2,\"line_count\":100}",
    };
    const bodies = [_][]const u8{ "lines: 2-2/3\n2: 乙\n", "lines: 2-3/3\n2: 乙\n3: 丙\n" };
    for (requests, bodies) |arguments, body| {
        const res = try tool.invoke(std.testing.allocator, .{ .id = "range", .name = "read", .arguments = arguments }, sandbox.env());
        defer std.testing.allocator.free(res.call_id);
        defer std.testing.allocator.free(res.output);
        try std.testing.expect(!res.failed);
        const expected = try std.fmt.allocPrint(std.testing.allocator, "file_hash: {s}\n{s}", .{ file_version.hash(contents), body });
        defer std.testing.allocator.free(expected);
        try std.testing.expectEqualStrings(expected, res.output);
    }
}

test "read：大行分页不截断行，空文件与非法范围处理一致" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "empty.txt", .data = "" });

    const empty = try tool.invoke(std.testing.allocator, .{ .id = "empty", .name = "read", .arguments = "{\"path\":\"empty.txt\"}" }, sandbox.env());
    defer std.testing.allocator.free(empty.call_id);
    defer std.testing.allocator.free(empty.output);
    try std.testing.expect(!empty.failed);
    try std.testing.expect(std.mem.endsWith(u8, empty.output, "lines: 0-0/0\n"));

    for ([_][]const u8{
        "{\"path\":\"empty.txt\",\"line_count\":2}",
        "{\"path\":\"empty.txt\",\"start_line\":0}",
        "{\"path\":\"empty.txt\",\"start_line\":1}",
        "{\"path\":\"empty.txt\",\"start_line\":1,\"line_count\":0}",
        "{\"path\":\"empty.txt\",\"start_line\":\"1\"}",
    }) |arguments| {
        const res = try tool.invoke(std.testing.allocator, .{ .id = "bad", .name = "read", .arguments = arguments }, sandbox.env());
        defer std.testing.allocator.free(res.call_id);
        defer std.testing.allocator.free(res.output);
        try std.testing.expect(res.failed);
    }

    const large_line = try std.testing.allocator.alloc(u8, stream.max_output_bytes + 1);
    defer std.testing.allocator.free(large_line);
    @memset(large_line, 'x');
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "large.txt", .data = large_line });
    const oversized = try tool.invoke(std.testing.allocator, .{ .id = "big", .name = "read", .arguments = "{\"path\":\"large.txt\"}" }, sandbox.env());
    try utils.expectResult(std.testing.allocator, oversized, "a requested line is too large to fit within the 256 KiB read response; choose another range", true);
}

test "read：大文件首读建索引，后续范围读取复用摘要和偏移" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    const contents = try std.testing.allocator.alloc(u8, @intCast(stream.small_file_limit + 128));
    defer std.testing.allocator.free(contents);
    for (contents, 0..) |*byte, index| byte.* = if (index % 16 == 15) '\n' else 'a';
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "large.txt", .data = contents });

    // 工具可用内存小于源文件，防止流式首读退回整文件分配。
    const budget = try std.testing.allocator.alloc(u8, 2 * 1024 * 1024);
    defer std.testing.allocator.free(budget);
    var bounded = std.heap.FixedBufferAllocator.init(budget);
    const first = try tool.invoke(bounded.allocator(), .{ .id = "first", .name = "read", .arguments = "{\"path\":\"large.txt\"}" }, sandbox.env());
    defer bounded.allocator().free(first.call_id);
    defer bounded.allocator().free(first.output);
    try std.testing.expect(!first.failed);
    try std.testing.expect(std.mem.indexOf(u8, first.output, "next_start_line:") != null);

    const ranged = try tool.invoke(std.testing.allocator, .{ .id = "range", .name = "read", .arguments = "{\"path\":\"large.txt\",\"start_line\":120000,\"line_count\":2}" }, sandbox.env());
    defer std.testing.allocator.free(ranged.call_id);
    defer std.testing.allocator.free(ranged.output);
    try std.testing.expect(!ranged.failed);
    try std.testing.expect(std.mem.startsWith(u8, ranged.output, "file_hash: "));
    try std.testing.expect(std.mem.indexOf(u8, ranged.output, "120000: ") != null);

    const changed = try std.testing.allocator.dupe(u8, contents);
    defer std.testing.allocator.free(changed);
    changed[0] = 'b';
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "large.txt", .data = changed });
    const refreshed = try tool.invoke(std.testing.allocator, .{ .id = "refreshed", .name = "read", .arguments = "{\"path\":\"large.txt\",\"start_line\":120000,\"line_count\":1}" }, sandbox.env());
    defer std.testing.allocator.free(refreshed.call_id);
    defer std.testing.allocator.free(refreshed.output);
    try std.testing.expect(!refreshed.failed);
    const changed_hash = try std.fmt.allocPrint(std.testing.allocator, "file_hash: {s}\n", .{file_version.hash(changed)});
    defer std.testing.allocator.free(changed_hash);
    try std.testing.expect(std.mem.startsWith(u8, refreshed.output, changed_hash));
}

fn checkReadAllocations(allocator: std.mem.Allocator, env: Tool.Env, arguments: []const u8) !void {
    const res = try tool.invoke(allocator, .{ .id = "allocation", .name = "read", .arguments = arguments }, env);
    defer allocator.free(res.call_id);
    defer allocator.free(res.output);
}

test "read：成功及失败结果的分配失败路径均不泄漏" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.writeFile(std.testing.io, .{ .sub_path = "text.txt", .data = "text\n" });
    try std.testing.checkAllAllocationFailures(std.testing.allocator, checkReadAllocations, .{ sandbox.env(), "{\"path\":\"text.txt\"}" });
    try std.testing.checkAllAllocationFailures(std.testing.allocator, checkReadAllocations, .{ sandbox.env(), "{\"path\":\"missing.txt\"}" });
}

test "read：拒绝非普通文件和超过 512 MiB 的稀疏文件" {
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);
    try sandbox.tmp.dir.createDir(std.testing.io, "directory", .default_dir);
    const directory = try tool.invoke(std.testing.allocator, .{ .id = "directory", .name = "read", .arguments = "{\"path\":\"directory\"}" }, sandbox.env());
    try utils.expectResult(std.testing.allocator, directory, "path is not a regular file", true);

    const sparse = try sandbox.tmp.dir.createFile(std.testing.io, "oversized.txt", .{});
    defer sparse.close(std.testing.io);
    try sparse.setLength(std.testing.io, file_version.max_file_bytes + 1);
    const oversized = try tool.invoke(std.testing.allocator, .{ .id = "oversized", .name = "read", .arguments = "{\"path\":\"oversized.txt\",\"start_line\":1}" }, sandbox.env());
    try utils.expectResult(std.testing.allocator, oversized, "file or generated content exceeds 512 MiB", true);
}
