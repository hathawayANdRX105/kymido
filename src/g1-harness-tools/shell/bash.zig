//! 使用已探测的 Bash 或 POSIX shell，保持会话工作目录下的命令语义。

const std = @import("std");
const Tool = @import("../root.zig").Tool;
const utils = @import("../utils.zig");
const shell = @import("root.zig");
const execute = @import("execute.zig");
const PlatformProfile = @import("../platform_profile.zig").PlatformProfile;

var fallback_shell: shell.Executable = .{ .executable = "sh", .interpreter = .posix };

pub const tool: Tool = .{
    .name = "bash",
    .description = "Run terminal commands for builds, tests, package operations and other command-line work in the session working directory. " ++
        "Required command contains the complete script, for example {\"command\":\"printf '%s\\n' hello\"}. " ++
        "Quote paths with spaces and use commands installed on the execution host. Each call starts a fresh process, so directory changes and variables do not persist between calls. " ++
        "Commands may read or modify paths outside the working directory. Calls time out after 3 minutes by default; pass timeout (milliseconds) to change it up to 10 minutes, and each output stream is limited to 32 KiB. " ++
        "A nonzero exit code marks the result failed, and stderr is returned separately in the output.",
    .risk = .write,
    .parameters = .{
        .properties = &.{
            .{ .name = "command", .kind = .string, .description = "Shell command line." },
            .{ .name = "timeout", .kind = .integer, .description = "Optional timeout in milliseconds before the command is stopped; defaults to 180000 (3 minutes), maximum 600000 (10 minutes). Raise it for long builds or test runs." },
        },
        .required = &.{"command"},
    },
    .context = &fallback_shell,
    .invoke_fn = invoke,
};

/// 拼接当前主机和实际 shell 的使用提示，返回值由 allocator 持有。
/// posix 为 true 时限制提示为 sh 语法，分配失败向上传播。
pub fn describe(allocator: std.mem.Allocator, os: shell.HostOs, posix: bool) std.mem.Allocator.Error![]u8 {
    const language = if (posix)
        "Use POSIX sh syntax. Bash-specific features are unavailable."
    else
        "Use Bash syntax.";
    const platform = switch (os) {
        .linux => "The execution host is Linux. Use Linux paths and commands installed on this host.",
        .macos => "The execution host is macOS. System utilities may use BSD options, so check supported flags before using GNU-specific options.",
        .windows => "The execution host is Windows with a Git for Windows, MSYS2 or Cygwin shell. Use that shell's path conventions and quote Windows paths containing spaces.",
        .android => "The execution host is Android. Available commands and writable paths depend on the app environment, so do not assume desktop utilities are installed.",
        .ios => "The execution host is iOS. Local execution requires an explicitly supplied shell.",
        .other => "Use the execution host's installed commands and path conventions.",
    };

    return std.fmt.allocPrint(allocator, "{s} {s} {s}", .{ tool.description, language, platform });
}

fn invoke(context: *anyopaque, allocator: std.mem.Allocator, call: Tool.Call, env: Tool.Env) Tool.Error!Tool.Result {
    var args = utils.Args.init(allocator, call) catch return error.Failed;
    defer args.deinit();

    const command = args.string("command") orelse return error.Failed;
    const shell_context: *const shell.Executable = @ptrCast(@alignCast(context));
    const argv = [_][]const u8{ shell_context.executable, "-c", command };
    return execute.run(allocator, call, env, &argv);
}

test "bash：执行命令、非零退出码标 failed、超时被截断" {
    var environ = try std.process.Environ.createMap(std.testing.environ, std.testing.allocator);
    defer environ.deinit();
    var profile = try PlatformProfile.detect(std.testing.allocator, std.testing.io, &environ);
    defer profile.deinit();
    if (profile.bash == null) return error.SkipZigTest;

    var configured_tool = tool;
    configured_tool.context = &profile.bash.?;
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);

    const ok = try configured_tool.invoke(std.testing.allocator, .{ .id = "c1", .name = "bash", .arguments = "{\"command\":\"echo hi\"}" }, sandbox.env());
    try utils.expectResult(std.testing.allocator, ok, "hi\n", false);

    const bad = try configured_tool.invoke(std.testing.allocator, .{ .id = "c2", .name = "bash", .arguments = "{\"command\":\"echo oops >&2; exit 3\"}" }, sandbox.env());
    defer std.testing.allocator.free(bad.call_id);
    defer std.testing.allocator.free(bad.output);
    try std.testing.expect(bad.failed);
    try std.testing.expectEqualStrings("exit 3\n\n[stderr]\noops\n", bad.output);

    const pwd = try configured_tool.invoke(std.testing.allocator, .{ .id = "c3", .name = "bash", .arguments = "{\"command\":\"pwd\"}" }, sandbox.env());
    defer std.testing.allocator.free(pwd.call_id);
    defer std.testing.allocator.free(pwd.output);
    try std.testing.expect(pwd.output.len > 0);
}

test "bash：输出超限被截断标 failed" {
    var environ = try std.process.Environ.createMap(std.testing.environ, std.testing.allocator);
    defer environ.deinit();
    var profile = try PlatformProfile.detect(std.testing.allocator, std.testing.io, &environ);
    defer profile.deinit();
    if (profile.bash == null) return error.SkipZigTest;

    var configured_tool = tool;
    configured_tool.context = &profile.bash.?;
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);

    // 连续字符超过 32 KiB 上限，具体内容不重要。
    const res = try configured_tool.invoke(std.testing.allocator, .{ .id = "c1", .name = "bash", .arguments = "{\"command\":\"head -c 40000 /dev/zero | tr '\\\\0' 'a'\"}" }, sandbox.env());
    defer std.testing.allocator.free(res.call_id);
    defer std.testing.allocator.free(res.output);
    try std.testing.expect(res.failed);
    try std.testing.expect(std.mem.indexOf(u8, res.output, "output exceeded") != null);
}

test "bash：timeout 覆盖默认超时" {
    var environ = try std.process.Environ.createMap(std.testing.environ, std.testing.allocator);
    defer environ.deinit();
    var profile = try PlatformProfile.detect(std.testing.allocator, std.testing.io, &environ);
    defer profile.deinit();
    if (profile.bash == null) return error.SkipZigTest;

    var configured_tool = tool;
    configured_tool.context = &profile.bash.?;
    var sandbox = try utils.Sandbox.init(std.testing.allocator);
    defer sandbox.deinit(std.testing.allocator);

    const res = try configured_tool.invoke(std.testing.allocator, .{ .id = "c1", .name = "bash", .arguments = "{\"command\":\"sleep 5\",\"timeout\":1000}" }, sandbox.env());
    defer std.testing.allocator.free(res.call_id);
    defer std.testing.allocator.free(res.output);
    try std.testing.expect(res.failed);
    try std.testing.expect(std.mem.indexOf(u8, res.output, "timed out after 1000ms") != null);
}
