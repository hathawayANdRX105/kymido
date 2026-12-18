//! 统一导出 Harness 平台能力和用途装配契约，供启动入口组合运行时。
//!
//! 启动时先探测实际执行主机，再由 ToolsetBuilder 校验用途所需的工具。
//! KYMIDO_HARNESS_PRESET 可选 review、coding、coding-pwsh。
//! 未配置时使用 coding，Windows 发现 PowerShell 7 时使用 coding-pwsh。
//! Toolset 持有工具路径和描述，必须在使用工具的 Runtime 退出后释放。

pub const PlatformProfile = @import("platform_profile.zig").PlatformProfile;
pub const HostOs = @import("platform_profile.zig").HostOs;
pub const UsagePreset = @import("preset.zig").UsagePreset;
pub const ToolsetBuilder = @import("builder.zig").ToolsetBuilder;
pub const Toolset = @import("builder.zig").Toolset;
pub const Diagnostic = @import("builder.zig").Diagnostic;
pub const Error = @import("builder.zig").Error;

test {
    _ = @import("preset.zig");
    _ = @import("platform_profile.zig");
    _ = @import("builder.zig");
}
