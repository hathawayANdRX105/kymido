//! 统一 shell 工具的进程限制和结果格式，避免不同命令语言产生不同执行契约。

const std = @import("std");
const Tool = @import("../root.zig").Tool;
const utils = @import("../utils.zig");

const max_output_bytes: usize = 32 * 1024;
const default_timeout_ms: i64 = 180_000;
const max_timeout_ms: i64 = 600_000;

/// 调用可传 timeout（毫秒）覆盖默认 180000 毫秒（3 分钟）；非正数回落到默认值，超过上限按上限。
fn timeoutMillis(allocator: std.mem.Allocator, call: Tool.Call) i64 {
    var args = utils.Args.init(allocator, call) catch return default_timeout_ms;
    defer args.deinit();
    const requested = args.integer("timeout") orelse return default_timeout_ms;
    if (requested <= 0) return default_timeout_ms;
    return @min(requested, max_timeout_ms);
}

pub fn run(allocator: std.mem.Allocator, call: Tool.Call, env: Tool.Env, argv: []const []const u8) Tool.Error!Tool.Result {
    const timeout_ms = timeoutMillis(allocator, call);
    const result = std.process.run(allocator, env.io, .{
        .argv = argv,
        .cwd = .{ .path = env.cwd },
        .stdout_limit = .limited(max_output_bytes),
        .stderr_limit = .limited(max_output_bytes),
        .timeout = .{ .duration = .{ .raw = .fromMilliseconds(timeout_ms), .clock = .awake } },
    }) catch |err| switch (err) {
        error.Timeout => {
            const message = try std.fmt.allocPrint(allocator, "command timed out after {d}ms", .{timeout_ms});
            defer allocator.free(message);
            return utils.result(allocator, call, message, true);
        },
        error.StreamTooLong => {
            const message = try std.fmt.allocPrint(allocator, "output exceeded {d} KiB", .{max_output_bytes / 1024});
            defer allocator.free(message);
            return utils.result(allocator, call, message, true);
        },
        error.OutOfMemory => return error.OutOfMemory,
        else => return utils.result(allocator, call, @errorName(err), true),
    };
    defer allocator.free(result.stdout);
    defer allocator.free(result.stderr);

    var output: std.ArrayList(u8) = .empty;
    defer output.deinit(allocator);

    if (!result.term.success()) {
        const prefix = switch (result.term) {
            .exited => |code| try std.fmt.allocPrint(allocator, "exit {d}\n", .{code}),
            else => try allocator.dupe(u8, "terminated abnormally\n"),
        };
        defer allocator.free(prefix);
        try output.appendSlice(allocator, prefix);
    }
    try output.appendSlice(allocator, result.stdout);
    if (result.stderr.len != 0) {
        try output.appendSlice(allocator, "\n[stderr]\n");
        try output.appendSlice(allocator, result.stderr);
    }

    const owned_output = try output.toOwnedSlice(allocator);
    errdefer allocator.free(owned_output);

    return .{
        .call_id = try allocator.dupe(u8, call.id),
        .output = owned_output,
        .failed = !result.term.success(),
    };
}
