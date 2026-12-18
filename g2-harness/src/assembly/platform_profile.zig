//! 装配前探测执行主机的能力，避免将客户端平台当作工具运行平台。

const std = @import("std");
const builtin = @import("builtin");
const shell = @import("../tool/shell/root.zig");
const discovery = @import("../tool/shell/discovery.zig");

pub const HostOs = shell.HostOs;

pub const PlatformProfile = struct {
    arena: std.heap.ArenaAllocator,
    os: HostOs,
    bash: ?shell.Executable,
    pwsh: ?shell.Executable,
    grep_available: bool,

    /// 按二进制目标和进程环境探测 shell，发现的路径由结果持有到 deinit。
    pub fn detect(allocator: std.mem.Allocator, io: std.Io, environ: *const std.process.Environ.Map) !PlatformProfile {
        var arena = std.heap.ArenaAllocator.init(allocator);
        errdefer arena.deinit();

        const profile_allocator = arena.allocator();
        const os = hostOs(builtin.os.tag, builtin.abi);
        const bash = try discovery.findBash(profile_allocator, io, environ, os);
        const pwsh = try discovery.findPwsh(profile_allocator, io, environ, os);

        return .{
            .arena = arena,
            .os = os,
            .bash = bash,
            .pwsh = pwsh,
            .grep_available = switch (os) {
                .linux, .macos, .windows => true,
                .android, .ios, .other => false,
            },
        };
    }

    pub fn deinit(self: *PlatformProfile) void {
        self.arena.deinit();
        self.* = undefined;
    }
};

fn hostOs(os: std.Target.Os.Tag, abi: std.Target.Abi) HostOs {
    return switch (os) {
        .linux => if (abi.isAndroid()) .android else .linux,
        .macos => .macos,
        .windows => .windows,
        .ios => .ios,
        else => .other,
    };
}

test "Android ABI 与桌面 Linux 分别识别" {
    try std.testing.expectEqual(HostOs.android, hostOs(.linux, .android));
    try std.testing.expectEqual(HostOs.linux, hostOs(.linux, .gnu));
    try std.testing.expectEqual(HostOs.ios, hostOs(.ios, .simulator));
}
