//! 工具模块入口（Zig 惯例）：工具契约 + 内置工具注册表。
//!
//! 层次上 Tool 契约与 Model / Storage 平级，都是「资源」：
//! Agent 直接消费它，Scheduler 透传它；所以放在 src/tool/ 而不是 runtime/，
//! 否则资源层会反向依赖调度层。
//!
//! - `root.zig`（本文件）：Tool / Env / Parameters / Call / Result 契约
//!   与内置工具 registry。契约放这里而不是单独文件：它是整个模块的定义，
//!   读工具实现的人从入口就能看到要实现什么。
//! - `utils.zig`：内置实现共用的 helper（参数解析、路径边界、测试夹具）。
//! - `read/` / `write/` / `grep/` / `shell/`：按平台装配的内置工具。
//!
//! `registry` 保留工具定义目录；运行入口应通过 ToolsetBuilder 按用途和平台装配。

const std = @import("std");
const builtin = @import("builtin");

pub const Tool = @import("core").harness_types.Tool;
pub const PlatformProfile = @import("platform_profile.zig").PlatformProfile;
pub const UsagePreset = @import("preset.zig").UsagePreset;
pub const ToolsetBuilder = @import("builder.zig").ToolsetBuilder;
pub const Toolset = @import("builder.zig").Toolset;
pub const Diagnostic = @import("builder.zig").Diagnostic;
pub const AssemblyError = @import("builder.zig").Error;
pub const HostOs = @import("platform_profile.zig").HostOs;
pub const shell = @import("shell/root.zig");
pub const bash = @import("shell/bash.zig");
pub const pwsh = @import("shell/pwsh.zig");

const read = @import("read/read.zig");
const write = @import("write/write.zig");
const grep_supported = supportsGrep(builtin.os.tag, builtin.abi);
const grep = if (grep_supported) @import("grep/grep.zig") else struct {};

fn supportsGrep(os: std.Target.Os.Tag, abi: std.Target.Abi) bool {
    return switch (os) {
        .linux => !abi.isAndroid(),
        .macos, .windows => true,
        else => false,
    };
}

/// 保留静态定义供工具测试和底层调用方使用，启动入口通过 Builder 选择可用工具。
pub const registry: []const Tool = if (grep_supported)
    &.{ read.tool, write.tool, grep.tool, bash.tool, pwsh.tool }
else
    &.{ read.tool, write.tool, bash.tool, pwsh.tool };

/// 从定义目录查询稳定工具名，当前目标没有该定义时返回 null。
pub fn find(name: []const u8) ?Tool {
    for (registry) |registered| {
        if (std.mem.eql(u8, registered.name, name)) return registered;
    }
    return null;
}

test {
    _ = @import("utils.zig");
    _ = read;
    _ = write;
    if (grep_supported) _ = grep;
    _ = bash;
    _ = pwsh;
    _ = @import("builder.zig");
    _ = @import("preset.zig");
}

test "移动目标不装配本地 grep 工具" {
    try std.testing.expect(!supportsGrep(.linux, .android));
    try std.testing.expect(!supportsGrep(.ios, .simulator));
    try std.testing.expect(supportsGrep(.linux, .gnu));
    try std.testing.expect(supportsGrep(.macos, .none));
    try std.testing.expect(supportsGrep(.windows, .msvc));
}
