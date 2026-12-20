//! 分别探测不同命令语言，避免将 PowerShell 或 WSL 启动器误报为本地主机 Bash。

const std = @import("std");
const Executable = @import("root.zig").Executable;
const HostOs = @import("root.zig").HostOs;

const probe_timeout_seconds: i64 = 2;
const probe_output_limit: usize = 1024;

/// 探测 Bash 或主机 POSIX shell，绝对路径由 allocator 分配，调用方负责释放。
/// 不支持或未找到时返回 null，分配失败向上传播。
pub fn findBash(allocator: std.mem.Allocator, io: std.Io, environ: *const std.process.Environ.Map, os: HostOs) !?Executable {
    if (os == .ios or os == .other) return null;

    var scratch_arena = std.heap.ArenaAllocator.init(allocator);
    defer scratch_arena.deinit();
    const scratch = scratch_arena.allocator();

    const found = switch (os) {
        .android, .linux, .macos => try findPosixBash(scratch, io, environ, os),
        .windows => try findWindowsBash(scratch, io, environ),
        .ios, .other => unreachable,
    } orelse return null;
    return try dupeExecutable(allocator, found);
}

/// 单独探测 PowerShell 7，绝对路径由 allocator 分配，调用方负责释放。
/// 不支持或未找到时返回 null，分配失败向上传播。
pub fn findPwsh(allocator: std.mem.Allocator, io: std.Io, environ: *const std.process.Environ.Map, os: HostOs) !?Executable {
    if (os == .ios or os == .other) return null;

    var scratch_arena = std.heap.ArenaAllocator.init(allocator);
    defer scratch_arena.deinit();
    const scratch = scratch_arena.allocator();

    const found = try findPowerShell(scratch, io, environ, os) orelse return null;
    return try dupeExecutable(allocator, found);
}

fn findPosixBash(allocator: std.mem.Allocator, io: std.Io, environ: *const std.process.Environ.Map, os: HostOs) !?Executable {
    var candidates: std.ArrayList([]const u8) = .empty;
    defer deinitCandidates(allocator, &candidates);

    try appendPosixBashCandidates(allocator, &candidates, environ.get("PATH") orelse "", os);
    for (candidates.items) |candidate| {
        const absolute = (try absoluteCandidate(allocator, io, candidate)) orelse continue;
        if (try probe(allocator, io, absolute, &bash_args)) return .{ .executable = absolute, .interpreter = if (std.mem.eql(u8, std.fs.path.basename(candidate), "sh")) .posix else .bash };
    }
    return null;
}

fn findWindowsBash(allocator: std.mem.Allocator, io: std.Io, environ: *const std.process.Environ.Map) !?Executable {
    var candidates: std.ArrayList([]const u8) = .empty;
    defer deinitCandidates(allocator, &candidates);

    try appendPathCandidates(allocator, &candidates, environ.get("PATH") orelse "", "bash.exe", true);
    if (environ.get("MSYS2_ROOT")) |root| try appendWindowsPath(allocator, &candidates, root, &.{ "usr", "bin", "bash.exe" });
    if (environ.get("CYGWIN_HOME")) |root| try appendWindowsPath(allocator, &candidates, root, &.{ "bin", "bash.exe" });

    if (environ.get("ProgramFiles")) |root| try appendGitAndMsysPaths(allocator, &candidates, root, true);
    if (environ.get("ProgramW6432")) |root| try appendGitAndMsysPaths(allocator, &candidates, root, true);
    if (environ.get("ProgramFiles(x86)")) |root| try appendGitAndMsysPaths(allocator, &candidates, root, false);
    if (environ.get("LOCALAPPDATA")) |root| try appendWindowsPath(allocator, &candidates, root, &.{ "Programs", "Git", "bin", "bash.exe" });

    for ([_][]const u8{
        "C:\\msys64\\usr\\bin\\bash.exe",
        "C:\\tools\\msys64\\usr\\bin\\bash.exe",
        "C:\\cygwin64\\bin\\bash.exe",
        "C:\\cygwin\\bin\\bash.exe",
    }) |candidate| try appendOwnedCandidate(allocator, &candidates, candidate);

    for (candidates.items) |candidate| {
        const absolute = (try absoluteCandidate(allocator, io, candidate)) orelse continue;
        if (try probe(allocator, io, absolute, &windows_bash_args)) return .{ .executable = absolute, .interpreter = .bash };
    }
    return null;
}

fn appendGitAndMsysPaths(allocator: std.mem.Allocator, candidates: *std.ArrayList([]const u8), root: []const u8, include_msys2: bool) !void {
    try appendWindowsPath(allocator, candidates, root, &.{ "Git", "bin", "bash.exe" });
    try appendWindowsPath(allocator, candidates, root, &.{ "Git", "usr", "bin", "bash.exe" });
    if (include_msys2) try appendWindowsPath(allocator, candidates, root, &.{ "msys64", "usr", "bin", "bash.exe" });
}

fn findPowerShell(allocator: std.mem.Allocator, io: std.Io, environ: *const std.process.Environ.Map, os: HostOs) !?Executable {
    var candidates: std.ArrayList([]const u8) = .empty;
    defer deinitCandidates(allocator, &candidates);

    if (os == .windows) {
        try appendPathCandidates(allocator, &candidates, environ.get("PATH") orelse "", "pwsh.exe", true);
        if (environ.get("ProgramFiles")) |root| try appendWindowsPath(allocator, &candidates, root, &.{ "PowerShell", "7", "pwsh.exe" });
        if (environ.get("ProgramW6432")) |root| try appendWindowsPath(allocator, &candidates, root, &.{ "PowerShell", "7", "pwsh.exe" });
        if (environ.get("ProgramFiles(x86)")) |root| try appendWindowsPath(allocator, &candidates, root, &.{ "PowerShell", "7", "pwsh.exe" });
    } else {
        try appendPathCandidates(allocator, &candidates, environ.get("PATH") orelse "", "pwsh", false);
    }

    for (candidates.items) |candidate| {
        const absolute = (try absoluteCandidate(allocator, io, candidate)) orelse continue;
        if (try probe(allocator, io, absolute, &powershell_7_args)) return .{ .executable = absolute, .interpreter = .powershell };
    }
    return null;
}

const bash_args = [_][]const u8{ "-c", "exit 0" };
const windows_bash_args = [_][]const u8{
    "-c",
    "test -n \"$BASH_VERSION\" && case \"$OSTYPE\" in msys*|cygwin*|mingw*) exit 0 ;; *) exit 1 ;; esac",
};
const powershell_7_args = [_][]const u8{
    "-NoProfile",
    "-NonInteractive",
    "-Command",
    "if ($PSVersionTable.PSVersion.Major -lt 7) { exit 1 }",
};

fn appendPosixBashCandidates(allocator: std.mem.Allocator, candidates: *std.ArrayList([]const u8), path_value: []const u8, os: HostOs) !void {
    try appendPathCandidates(allocator, candidates, path_value, "bash", false);
    // 精简环境可能没有 PATH，保留标准位置作为回退。
    // Android 先尝试 Bash，再使用系统 shell。
    if (os != .android) {
        try appendOwnedCandidate(allocator, candidates, "/usr/bin/bash");
        try appendOwnedCandidate(allocator, candidates, "/bin/bash");
    }
    if (os == .android) {
        try appendOwnedCandidate(allocator, candidates, "/system/bin/sh");
        try appendPathCandidates(allocator, candidates, path_value, "sh", false);
    } else {
        try appendOwnedCandidate(allocator, candidates, "/usr/bin/sh");
        try appendOwnedCandidate(allocator, candidates, "/bin/sh");
        try appendPathCandidates(allocator, candidates, path_value, "sh", false);
    }
}

fn appendPathCandidates(allocator: std.mem.Allocator, candidates: *std.ArrayList([]const u8), path_value: []const u8, executable: []const u8, windows: bool) !void {
    var entries = std.mem.splitScalar(u8, path_value, if (windows) ';' else ':');
    while (entries.next()) |entry| {
        if (entry.len == 0) continue;
        const candidate = if (windows)
            try joinWindowsPath(allocator, &.{ entry, executable })
        else
            try std.fs.path.join(allocator, &.{ entry, executable });
        errdefer allocator.free(candidate);
        try candidates.append(allocator, candidate);
    }
}

fn appendWindowsPath(allocator: std.mem.Allocator, candidates: *std.ArrayList([]const u8), root: []const u8, parts: []const []const u8) !void {
    const count = parts.len + 1;
    const paths = try allocator.alloc([]const u8, count);
    defer allocator.free(paths);
    paths[0] = root;
    @memcpy(paths[1..], parts);
    const candidate = try joinWindowsPath(allocator, paths);
    errdefer allocator.free(candidate);
    try candidates.append(allocator, candidate);
}

fn appendOwnedCandidate(allocator: std.mem.Allocator, candidates: *std.ArrayList([]const u8), path: []const u8) !void {
    const candidate = try allocator.dupe(u8, path);
    errdefer allocator.free(candidate);
    try candidates.append(allocator, candidate);
}

fn joinWindowsPath(allocator: std.mem.Allocator, parts: []const []const u8) ![]u8 {
    var result: std.ArrayList(u8) = .empty;
    defer result.deinit(allocator);

    for (parts) |part| {
        if (part.len == 0) continue;
        if (result.items.len > 0 and !isWindowsSeparator(result.items[result.items.len - 1])) {
            try result.append(allocator, '\\');
        }
        const normalized = if (result.items.len == 0) part else std.mem.trimStart(u8, part, "\\/");
        for (normalized) |char| try result.append(allocator, if (char == '/') '\\' else char);
    }
    return try result.toOwnedSlice(allocator);
}

fn isWindowsSeparator(char: u8) bool {
    return char == '\\' or char == '/';
}

fn absoluteCandidate(allocator: std.mem.Allocator, io: std.Io, candidate: []const u8) !?[]u8 {
    if (std.fs.path.isAbsolute(candidate)) return try std.fs.path.resolveAlloc(allocator, &.{candidate});

    const cwd = std.process.currentPathAlloc(io, allocator) catch |err| switch (err) {
        error.OutOfMemory => return error.OutOfMemory,
        else => return null,
    };
    defer allocator.free(cwd);
    return try std.fs.path.resolveAlloc(allocator, &.{ cwd, candidate });
}

fn deinitCandidates(allocator: std.mem.Allocator, candidates: *std.ArrayList([]const u8)) void {
    for (candidates.items) |candidate| allocator.free(candidate);
    candidates.deinit(allocator);
}

fn dupeExecutable(allocator: std.mem.Allocator, found: Executable) !Executable {
    return .{ .executable = try allocator.dupe(u8, found.executable), .interpreter = found.interpreter };
}

fn probe(allocator: std.mem.Allocator, io: std.Io, executable: []const u8, args: []const []const u8) !bool {
    // 不存在的候选不 spawn：std 在 exec 失败路径上不回收子进程，会留下僵尸。
    std.Io.Dir.cwd().access(io, executable, .{}) catch return false;
    const argv = try allocator.alloc([]const u8, args.len + 1);
    defer allocator.free(argv);
    argv[0] = executable;
    @memcpy(argv[1..], args);

    const result = std.process.run(allocator, io, .{
        .argv = argv,
        .stdout_limit = .limited(probe_output_limit),
        .stderr_limit = .limited(probe_output_limit),
        .timeout = .{ .duration = .{ .raw = .fromSeconds(probe_timeout_seconds), .clock = .awake } },
    }) catch |err| switch (err) {
        error.OutOfMemory => return error.OutOfMemory,
        else => return false,
    };
    defer allocator.free(result.stdout);
    defer allocator.free(result.stderr);
    return result.term.success();
}

test "PATH 候选路径保留 Windows 分隔符和空格" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    var candidates: std.ArrayList([]const u8) = .empty;
    defer deinitCandidates(arena.allocator(), &candidates);

    try appendPathCandidates(arena.allocator(), &candidates, "C:\\Program Files\\Git\\bin;D:\\MSYS2\\usr\\bin", "bash.exe", true);

    try std.testing.expectEqual(@as(usize, 2), candidates.items.len);
    try std.testing.expectEqualStrings("C:\\Program Files\\Git\\bin\\bash.exe", candidates.items[0]);
    try std.testing.expectEqualStrings("D:\\MSYS2\\usr\\bin\\bash.exe", candidates.items[1]);
}

test "Android 的 Bash 候选路径保留系统 shell 回退" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    var candidates: std.ArrayList([]const u8) = .empty;
    defer deinitCandidates(arena.allocator(), &candidates);

    try appendPosixBashCandidates(arena.allocator(), &candidates, "/data/data/com.termux/files/usr/bin", .android);

    try std.testing.expectEqual(@as(usize, 3), candidates.items.len);
    try std.testing.expectEqualStrings("/data/data/com.termux/files/usr/bin/bash", candidates.items[0]);
    try std.testing.expectEqualStrings("/system/bin/sh", candidates.items[1]);
    try std.testing.expectEqualStrings("/data/data/com.termux/files/usr/bin/sh", candidates.items[2]);
}

test "iOS 跳过 shell 探测" {
    var environ = std.process.Environ.Map.init(std.testing.allocator);
    defer environ.deinit();
    var failing = std.testing.FailingAllocator.init(std.testing.allocator, .{ .fail_index = 0 });

    try std.testing.expect((try findBash(failing.allocator(), std.testing.io, &environ, .ios)) == null);
    try std.testing.expect((try findPwsh(failing.allocator(), std.testing.io, &environ, .ios)) == null);
    try std.testing.expectEqual(@as(usize, 0), failing.alloc_index);
}

test "PATH 候选路径构造在分配失败时回收内存" {
    try std.testing.checkAllAllocationFailures(std.testing.allocator, struct {
        fn run(allocator: std.mem.Allocator) !void {
            var candidates: std.ArrayList([]const u8) = .empty;
            defer deinitCandidates(allocator, &candidates);
            try appendPathCandidates(allocator, &candidates, "C:\\Program Files\\Git\\bin;D:\\MSYS2\\usr\\bin", "bash.exe", true);
        }
    }.run, .{});
}

test "探测到的 Bash 保存为绝对路径" {
    var environ = try std.process.Environ.createMap(std.testing.environ, std.testing.allocator);
    defer environ.deinit();
    const found = try findBash(std.testing.allocator, std.testing.io, &environ, .linux) orelse return error.SkipZigTest;
    defer std.testing.allocator.free(found.executable);

    try std.testing.expect(std.fs.path.isAbsolute(found.executable));
}
