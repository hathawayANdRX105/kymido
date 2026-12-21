//! 独立提供 PowerShell 7 命令语义，与 Bash 共用进程限制。

const std = @import("std");
const builtin = @import("builtin");
const Tool = @import("../root.zig").Tool;
const utils = @import("../utils.zig");
const shell = @import("root.zig");
const execute = @import("execute.zig");
const PlatformProfile = @import("../platform_profile.zig").PlatformProfile;

var fallback_shell: shell.Executable = .{ .executable = "pwsh", .interpreter = .powershell };

pub const tool: Tool = .{
    .name = "pwsh",
    .description = "Run PowerShell 7 commands for builds, tests, package operations and other command-line work in the session working directory. " ++
        "Required command contains the complete script, for example {\"command\":\"Get-ChildItem -LiteralPath .\"}. " ++
        "Use $env:NAME for environment variables, single quotes for literal strings and -LiteralPath when a path contains wildcard characters. " ++
        "Each call starts a fresh noninteractive process without loading a profile, so directory changes and variables do not persist between calls. " ++
        "Commands may read or modify paths outside the working directory. Calls time out after 3 minutes by default; pass timeout (milliseconds) to change it up to 10 minutes, and each output stream is limited to 32 KiB. " ++
        "PowerShell errors stop the script, the last native command's exit code becomes the process exit code, and stderr is included in the result.",
    .risk = .write,
    .parameters = .{
        .properties = &.{
            .{ .name = "command", .kind = .string, .description = "PowerShell command line." },
            .{ .name = "timeout", .kind = .integer, .description = "Optional timeout in milliseconds before the command is stopped; defaults to 180000 (3 minutes), maximum 600000 (10 minutes). Raise it for long builds or test runs." },
        },
        .required = &.{"command"},
    },
    .context = &fallback_shell,
    .invoke_fn = invoke,
};

fn invoke(context: *anyopaque, allocator: std.mem.Allocator, call: Tool.Call, env: Tool.Env) Tool.Error!Tool.Result {
    var args = utils.Args.init(allocator, call) catch return error.Failed;
    defer args.deinit();

    const command = args.string("command") orelse return error.Failed;
    const shell_context: *const shell.Executable = @ptrCast(@alignCast(context));
    const script = try commandScript(allocator, command);
    defer allocator.free(script);
    const argv = commandArgs(shell_context.executable, script);
    return execute.run(allocator, call, env, &argv);
}

fn commandScript(allocator: std.mem.Allocator, command: []const u8) std.mem.Allocator.Error![]u8 {
    return std.fmt.allocPrint(
        allocator,
        "$ErrorActionPreference = 'Stop'\n{s}\nif ($null -ne $LASTEXITCODE) {{ exit $LASTEXITCODE }}\n",
        .{command},
    );
}

fn commandArgs(executable: []const u8, script: []const u8) [6][]const u8 {
    return .{ executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script };
}

test "PowerShell 参数保留原始命令作为一个参数" {
    const allocator = std.testing.allocator;
    const command = "Write-Output 'hello world'";
    const script = try commandScript(allocator, command);
    defer allocator.free(script);
    const argv = commandArgs("pwsh", script);

    try std.testing.expectEqual(@as(usize, 6), argv.len);
    try std.testing.expect(std.mem.indexOf(u8, argv[5], command) != null);
    try std.testing.expect(std.mem.startsWith(u8, argv[5], "$ErrorActionPreference = 'Stop'\n"));
    try std.testing.expect(std.mem.endsWith(u8, argv[5], "if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }\n"));
}

test "PowerShell 执行结果包含 cmdlet 错误和原生命令退出码" {
    const allocator = std.testing.allocator;
    var environ = try std.process.Environ.createMap(std.testing.environ, allocator);
    defer environ.deinit();
    var profile = try PlatformProfile.detect(allocator, std.testing.io, &environ);
    defer profile.deinit();
    if (profile.pwsh == null) return error.SkipZigTest;

    var configured_tool = tool;
    configured_tool.context = &profile.pwsh.?;
    var sandbox = try utils.Sandbox.init(allocator);
    defer sandbox.deinit(allocator);

    const success = try configured_tool.invoke(allocator, .{
        .id = "powershell-success",
        .name = "pwsh",
        .arguments = "{\"command\":\"Write-Output 'hello'\"}",
    }, sandbox.env());
    defer allocator.free(success.call_id);
    defer allocator.free(success.output);
    try std.testing.expect(!success.failed);
    try std.testing.expectEqualStrings("hello", std.mem.trimEnd(u8, success.output, "\r\n"));

    const failed_arguments = if (builtin.os.tag == .windows)
        "{\"command\":\"& $env:ComSpec /c exit 7\"}"
    else
        "{\"command\":\"& sh -c 'exit 7'\"}";
    const failed = try configured_tool.invoke(allocator, .{
        .id = "powershell-native-failure",
        .name = "pwsh",
        .arguments = failed_arguments,
    }, sandbox.env());
    defer allocator.free(failed.call_id);
    defer allocator.free(failed.output);
    try std.testing.expect(failed.failed);
    try std.testing.expect(std.mem.startsWith(u8, failed.output, "exit 7\n"));

    const cmdlet_failure = try configured_tool.invoke(allocator, .{
        .id = "powershell-cmdlet-failure",
        .name = "pwsh",
        .arguments = "{\"command\":\"Write-Error 'failure'\"}",
    }, sandbox.env());
    defer allocator.free(cmdlet_failure.call_id);
    defer allocator.free(cmdlet_failure.output);
    try std.testing.expect(cmdlet_failure.failed);
}
