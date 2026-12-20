//! read/write 基准直接调用生产工具，保留 Harness 调用与原子发布开销。

const std = @import("std");
const Tool = @import("harness_tools").Tool;

const sample_count: usize = 3;
const SizeResult = struct {
    size_kib: usize,
    first_read_us: i64,
    repeat_two_line_median_us: i64,
    atomic_one_line_median_us: i64,
    cache: []const u8 = "warm OS cache",
};

const Report = struct {
    benchmark: []const u8 = "read-write",
    results: [3]SizeResult,
};

pub fn run(allocator: std.mem.Allocator, io: std.Io, writer: *std.Io.Writer) !void {
    const read_tool = try findTool("read");
    const write_tool = try findTool("write");
    const cwd = try createBenchmarkCwd(allocator, io);
    defer allocator.free(cwd.relative);
    defer allocator.free(cwd.path);
    defer cwd.parent.deleteTree(io, cwd.relative) catch {};
    defer cwd.dir.close(io);
    const env: Tool.Env = .{ .io = io, .cwd = cwd.path };

    const sizes = [_]usize{ 64 * 1024, 5 * 1024 * 1024, 32 * 1024 * 1024 };
    var report: Report = .{ .results = undefined };
    for (sizes, 0..) |size, size_index| {
        report.results[size_index] = try runSize(allocator, io, cwd.dir, env, read_tool, write_tool, size, size_index);
    }

    const json = try std.json.Stringify.valueAlloc(allocator, report, .{});
    defer allocator.free(json);
    try writer.writeAll(json);
    try writer.writeByte('\n');
}

const BenchmarkCwd = struct {
    parent: std.Io.Dir,
    dir: std.Io.Dir,
    relative: []u8,
    path: []u8,
};

fn createBenchmarkCwd(allocator: std.mem.Allocator, io: std.Io) !BenchmarkCwd {
    const parent = std.Io.Dir.cwd();
    try parent.createDirPath(io, ".zig-cache/tmp");
    var random_bytes: [12]u8 = undefined;
    io.random(&random_bytes);
    const suffix = std.fmt.bytesToHex(random_bytes, .lower);
    const relative = try std.fmt.allocPrint(allocator, ".zig-cache/tmp/read-write-benchmark-{s}", .{suffix});
    errdefer allocator.free(relative);
    const dir = try parent.createDirPathOpen(io, relative, .{});
    errdefer parent.deleteTree(io, relative) catch {};
    errdefer dir.close(io);
    const process_cwd = try std.process.currentPathAlloc(io, allocator);
    defer allocator.free(process_cwd);
    const path = try std.fs.path.resolveAlloc(allocator, &.{ process_cwd, relative });
    return .{ .parent = parent, .dir = dir, .relative = relative, .path = path };
}

fn findTool(name: []const u8) error{ToolNotRegistered}!Tool {
    for (@import("harness_tools").registry) |tool| {
        if (std.mem.eql(u8, tool.name, name)) return tool;
    }
    return error.ToolNotRegistered;
}

fn runSize(
    allocator: std.mem.Allocator,
    io: std.Io,
    dir: std.Io.Dir,
    env: Tool.Env,
    read_tool: Tool,
    write_tool: Tool,
    size: usize,
    size_index: usize,
) !SizeResult {
    const contents = try allocator.alloc(u8, size);
    defer allocator.free(contents);
    for (contents, 0..) |*byte, index| byte.* = if (index % 128 == 127) '\n' else 'a';

    const path = try std.fmt.allocPrint(allocator, "bench-{d}.txt", .{size_index});
    defer allocator.free(path);
    try dir.writeFile(io, .{ .sub_path = path, .data = contents });

    const full_read_args = try std.json.Stringify.valueAlloc(allocator, .{ .path = path }, .{});
    defer allocator.free(full_read_args);
    const first_start = std.Io.Clock.awake.now(io);
    const first = try invoke(allocator, read_tool, env, "first", full_read_args);
    const first_read_us = first_start.durationTo(std.Io.Clock.awake.now(io)).toMicroseconds();
    defer allocator.free(first.call_id);
    defer allocator.free(first.output);
    if (first.failed) return error.ReadFailed;
    const expected_hash = try parseHash(allocator, first.output);
    defer allocator.free(expected_hash);

    const total_lines = std.mem.count(u8, contents, "\n");
    const range_start = total_lines - 1;
    const range_args = try std.fmt.allocPrint(allocator, "{{\"path\":\"{s}\",\"start_line\":{d},\"line_count\":2}}", .{ path, range_start });
    defer allocator.free(range_args);
    var range_samples: [sample_count]i64 = undefined;
    for (&range_samples) |*sample| {
        const start = std.Io.Clock.awake.now(io);
        const result = try invoke(allocator, read_tool, env, "range", range_args);
        sample.* = start.durationTo(std.Io.Clock.awake.now(io)).toMicroseconds();
        defer allocator.free(result.call_id);
        defer allocator.free(result.output);
        if (result.failed) return error.ReadFailed;
    }

    var write_samples: [sample_count]i64 = undefined;
    for (&write_samples) |*sample| {
        try dir.writeFile(io, .{ .sub_path = path, .data = contents });
        const arguments = try std.fmt.allocPrint(allocator, "{{\"path\":\"{s}\",\"start_line\":{d},\"content\":\"changed\",\"expected_hash\":\"{s}\"}}", .{ path, range_start, expected_hash });
        defer allocator.free(arguments);

        const start = std.Io.Clock.awake.now(io);
        const result = try invoke(allocator, write_tool, env, "write", arguments);
        sample.* = start.durationTo(std.Io.Clock.awake.now(io)).toMicroseconds();
        defer allocator.free(result.call_id);
        defer allocator.free(result.output);
        if (result.failed) return error.WriteFailed;
    }

    return .{
        .size_kib = size / 1024,
        .first_read_us = first_read_us,
        .repeat_two_line_median_us = median(&range_samples),
        .atomic_one_line_median_us = median(&write_samples),
    };
}

fn invoke(
    allocator: std.mem.Allocator,
    tool: Tool,
    env: Tool.Env,
    id: []const u8,
    arguments: []const u8,
) !Tool.Result {
    return tool.invoke(allocator, .{ .id = id, .name = tool.name, .arguments = arguments }, env);
}

fn parseHash(allocator: std.mem.Allocator, output: []const u8) ![]u8 {
    const prefix = "file_hash: ";
    if (!std.mem.startsWith(u8, output, prefix) or output.len < prefix.len + 64) return error.InvalidReadHash;
    return allocator.dupe(u8, output[prefix.len .. prefix.len + 64]);
}

fn median(samples: *[sample_count]i64) i64 {
    std.mem.sort(i64, samples, {}, std.sort.asc(i64));
    return samples[sample_count / 2];
}
