//! 每种用途完整声明工具集合，避免预设之间形成继承链。

pub const ToolName = enum {
    read,
    write,
    grep,
    bash,
    pwsh,

    /// 使用稳定工具名查询定义目录，避免配置名随内部枚举拼写变化。
    pub fn text(self: ToolName) []const u8 {
        return switch (self) {
            .read => "read",
            .write => "write",
            .grep => "grep",
            .bash => "bash",
            .pwsh => "pwsh",
        };
    }
};

pub const UsagePreset = enum {
    review,
    coding,
    coding_pwsh,

    /// 每个预设独立给出完整工具集合，不依赖其他预设。
    pub fn tools(self: UsagePreset) []const ToolName {
        return switch (self) {
            .review => &.{ .read, .grep },
            .coding => &.{ .read, .write, .grep, .bash },
            .coding_pwsh => &.{ .read, .write, .grep, .pwsh },
        };
    }

    /// 在配置边界转换稳定预设名，未知名称返回 null。
    pub fn parse(value: []const u8) ?UsagePreset {
        if (@import("std").mem.eql(u8, value, "review")) return .review;
        if (@import("std").mem.eql(u8, value, "coding")) return .coding;
        if (@import("std").mem.eql(u8, value, "coding-pwsh")) return .coding_pwsh;
        return null;
    }

    /// 未显式配置时使用 coding，Windows 发现 PowerShell 时选择 coding-pwsh。
    pub fn initial(os: @import("../tool/shell/root.zig").HostOs, pwsh_available: bool) UsagePreset {
        return switch (os) {
            .windows => if (pwsh_available) .coding_pwsh else .coding,
            .linux, .macos, .android, .ios, .other => .coding,
        };
    }
};

test "用途预设分别声明完整工具集" {
    try @import("std").testing.expectEqualSlices(ToolName, &.{ .read, .grep }, UsagePreset.review.tools());
    try @import("std").testing.expectEqualSlices(ToolName, &.{ .read, .write, .grep, .bash }, UsagePreset.coding.tools());
    try @import("std").testing.expectEqualSlices(ToolName, &.{ .read, .write, .grep, .pwsh }, UsagePreset.coding_pwsh.tools());
    try @import("std").testing.expectEqual(UsagePreset.coding_pwsh, UsagePreset.parse("coding-pwsh").?);
    try @import("std").testing.expectEqual(UsagePreset.coding_pwsh, UsagePreset.initial(.windows, true));
    try @import("std").testing.expectEqual(UsagePreset.coding, UsagePreset.initial(.ios, false));
    try @import("std").testing.expect(UsagePreset.parse("chat") == null);
}
