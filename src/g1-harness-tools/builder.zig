//! 按主机能力校验平铺用途预设，避免向模型提供当前主机无法执行的工具。

const std = @import("std");
const tools_module = @import("root.zig");
const Tool = tools_module.Tool;
const bash = tools_module.bash;
const shell = tools_module.shell;
const PlatformProfile = tools_module.PlatformProfile;
const UsagePreset = @import("preset.zig").UsagePreset;

pub const Error = std.mem.Allocator.Error || error{
    BashUnavailable,
    PowerShellUnavailable,
    ToolUnavailable,
    DuplicateTool,
};

pub const Diagnostic = enum {
    grep_unavailable,

    /// 说明可选工具被省略的原因，供启动入口输出诊断。
    pub fn message(self: Diagnostic) []const u8 {
        return switch (self) {
            .grep_unavailable => "grep was omitted because this build does not include its native search library",
        };
    }
};

pub const Toolset = struct {
    allocator: std.mem.Allocator,
    profile: *PlatformProfile,
    tools: []Tool,
    diagnostics: []Diagnostic,

    /// 工具使用方全部退出后，释放工具列表及其持有的平台路径和描述。
    pub fn deinit(self: *Toolset) void {
        self.allocator.free(self.diagnostics);
        self.allocator.free(self.tools);
        self.profile.deinit();
        self.allocator.destroy(self.profile);
        self.* = undefined;
    }
};

/// 装配前借用输入，装配后由结果独立持有平台路径、工具描述和参数 schema。
pub const ToolsetBuilder = struct {
    profile: *const PlatformProfile,
    preset: UsagePreset,
    extra_tools: []const Tool = &.{},

    /// 借用主机能力和完整用途预设，直到 build 完成。
    pub fn init(profile: *const PlatformProfile, preset: UsagePreset) ToolsetBuilder {
        return .{ .profile = profile, .preset = preset };
    }

    /// 在预设工具后追加扩展工具，原构建器保持可复用。
    /// 工具切片借用到 build 完成，每个工具的 context 必须比装配结果存活更久。
    pub fn withTools(self: ToolsetBuilder, extra_tools: []const Tool) ToolsetBuilder {
        var copy = self;
        copy.extra_tools = extra_tools;
        return copy;
    }

    /// 复制 shell 路径和工具描述，使结果不再借用输入 profile。
    /// 缺少必需 shell、工具定义或出现重名时返回错误，分配失败时回收部分结果。
    pub fn build(self: ToolsetBuilder, allocator: std.mem.Allocator) Error!Toolset {
        const owned_profile = try allocator.create(PlatformProfile);
        errdefer allocator.destroy(owned_profile);

        owned_profile.* = self.profile.*;
        owned_profile.arena = .init(allocator);
        errdefer owned_profile.deinit();

        const profile_allocator = owned_profile.arena.allocator();
        if (self.profile.bash) |context| {
            owned_profile.bash = .{
                .executable = try profile_allocator.dupe(u8, context.executable),
                .interpreter = context.interpreter,
            };
        }
        if (self.profile.pwsh) |context| {
            owned_profile.pwsh = .{
                .executable = try profile_allocator.dupe(u8, context.executable),
                .interpreter = context.interpreter,
            };
        }

        var tools: std.ArrayList(Tool) = .empty;
        defer tools.deinit(allocator);
        var diagnostics: std.ArrayList(Diagnostic) = .empty;
        defer diagnostics.deinit(allocator);

        for (self.preset.tools()) |name| {
            if (name == .grep and !owned_profile.grep_available) {
                try diagnostics.append(allocator, .grep_unavailable);
                continue;
            }

            const configured = tools_module.find(name.text()) orelse {
                // grep 是可选工具：移动目标不编译其定义时降级为诊断，不阻断装配。
                if (name == .grep) {
                    try diagnostics.append(allocator, .grep_unavailable);
                    continue;
                }
                return error.ToolUnavailable;
            };
            var owned = try copyTool(profile_allocator, configured);
            switch (name) {
                .bash => {
                    if (owned_profile.bash == null) return error.BashUnavailable;
                    owned.context = &owned_profile.bash.?;
                    owned.description = try bash.describe(profile_allocator, owned_profile.os, owned_profile.bash.?.interpreter == .posix);
                },
                .pwsh => {
                    if (owned_profile.pwsh == null) return error.PowerShellUnavailable;
                    owned.context = &owned_profile.pwsh.?;
                },
                .read, .write, .grep => {},
            }
            try appendUnique(allocator, &tools, owned);
        }

        for (self.extra_tools) |tool| {
            const owned = try copyTool(profile_allocator, tool);
            try appendUnique(allocator, &tools, owned);
        }

        const owned_tools = try tools.toOwnedSlice(allocator);
        errdefer allocator.free(owned_tools);
        const owned_diagnostics = try diagnostics.toOwnedSlice(allocator);

        return .{
            .allocator = allocator,
            .profile = owned_profile,
            .tools = owned_tools,
            .diagnostics = owned_diagnostics,
        };
    }
};

fn copyTool(allocator: std.mem.Allocator, tool: Tool) std.mem.Allocator.Error!Tool {
    const properties = try allocator.alloc(Tool.Parameters.Property, tool.parameters.properties.len);
    for (tool.parameters.properties, 0..) |property, index| {
        properties[index] = .{
            .name = try allocator.dupe(u8, property.name),
            .kind = property.kind,
            .description = try allocator.dupe(u8, property.description),
        };
    }

    const required = try allocator.alloc([]const u8, tool.parameters.required.len);
    for (tool.parameters.required, 0..) |name, index| {
        required[index] = try allocator.dupe(u8, name);
    }

    return .{
        .name = try allocator.dupe(u8, tool.name),
        .description = try allocator.dupe(u8, tool.description),
        .risk = tool.risk,
        .parameters = .{ .properties = properties, .required = required },
        .context = tool.context,
        .invoke_fn = tool.invoke_fn,
    };
}

fn appendUnique(allocator: std.mem.Allocator, tools: *std.ArrayList(Tool), tool: Tool) Error!void {
    for (tools.items) |existing| {
        if (std.mem.eql(u8, existing.name, tool.name)) return error.DuplicateTool;
    }
    try tools.append(allocator, tool);
}

fn makeProfile(allocator: std.mem.Allocator, executable: []const u8) !PlatformProfile {
    var arena = std.heap.ArenaAllocator.init(allocator);
    errdefer arena.deinit();

    const owned_executable = try arena.allocator().dupe(u8, executable);

    return .{
        .arena = arena,
        .os = .linux,
        .bash = .{ .executable = owned_executable, .interpreter = .bash },
        .pwsh = null,
        .grep_available = true,
    };
}

test "ToolsetBuilder 复制 shell 路径，释放输入 profile 后工具仍然有效" {
    var profile = try makeProfile(std.testing.allocator, "test-bash");
    var profile_alive = true;
    defer if (profile_alive) profile.deinit();

    var built = try ToolsetBuilder.init(&profile, .coding).build(std.testing.allocator);
    defer built.deinit();
    profile.deinit();
    profile_alive = false;

    const expected_len: usize = if (tools_module.find("grep") != null) 4 else 3;
    try std.testing.expectEqual(expected_len, built.tools.len);
    const bash_index = built.tools.len - 1;
    try std.testing.expectEqualStrings("bash", built.tools[bash_index].name);
    const context: *const shell.Executable = @ptrCast(@alignCast(built.tools[bash_index].context.?));
    try std.testing.expectEqualStrings("test-bash", context.executable);
    try std.testing.expect(std.mem.indexOf(u8, built.tools[bash_index].description, "The execution host is Linux.") != null);
}

test "工具描述只拼接当前主机与实际 shell 的提示" {
    const cases = [_]struct {
        os: shell.HostOs,
        interpreter: shell.Interpreter,
        expected_platform: []const u8,
        expected_language: []const u8,
    }{
        .{ .os = .linux, .interpreter = .bash, .expected_platform = "The execution host is Linux.", .expected_language = "Use Bash syntax." },
        .{ .os = .macos, .interpreter = .bash, .expected_platform = "The execution host is macOS.", .expected_language = "Use Bash syntax." },
        .{ .os = .windows, .interpreter = .bash, .expected_platform = "The execution host is Windows", .expected_language = "Use Bash syntax." },
        .{ .os = .android, .interpreter = .posix, .expected_platform = "The execution host is Android.", .expected_language = "Use POSIX sh syntax." },
    };

    for (cases) |case| {
        var profile = try makeProfile(std.testing.allocator, "test-shell");
        defer profile.deinit();
        profile.os = case.os;
        profile.bash.?.interpreter = case.interpreter;
        var toolset = try ToolsetBuilder.init(&profile, .coding).build(std.testing.allocator);
        defer toolset.deinit();

        const description = toolset.tools[toolset.tools.len - 1].description;
        try std.testing.expect(std.mem.indexOf(u8, description, case.expected_platform) != null);
        try std.testing.expect(std.mem.indexOf(u8, description, case.expected_language) != null);
        if (case.os != .android) try std.testing.expect(std.mem.indexOf(u8, description, "Android") == null);
        if (case.interpreter == .posix) try std.testing.expect(std.mem.indexOf(u8, description, "Use Bash syntax.") == null);
    }
}

test "ToolsetBuilder 追加扩展工具并拒绝工具重名" {
    var profile = try makeProfile(std.testing.allocator, "test-bash");
    defer profile.deinit();

    const extra_tools = [_]Tool{
        .{ .name = "extra", .description = "", .risk = .read },
    };
    const builder = ToolsetBuilder.init(&profile, .review).withTools(&extra_tools);
    var built = try builder.build(std.testing.allocator);
    defer built.deinit();

    const review_len: usize = if (tools_module.find("grep") != null) 2 else 1;
    try std.testing.expectEqual(review_len + 1, built.tools.len);
    try std.testing.expectEqualStrings("extra", built.tools[built.tools.len - 1].name);

    const duplicates = [_]Tool{
        .{ .name = "extra", .description = "first", .risk = .read },
        .{ .name = "extra", .description = "second", .risk = .write },
    };
    try std.testing.expectError(
        error.DuplicateTool,
        ToolsetBuilder.init(&profile, .review).withTools(&duplicates).build(std.testing.allocator),
    );

    const preset_duplicate = [_]Tool{
        .{ .name = "read", .description = "", .risk = .read },
    };
    try std.testing.expectError(
        error.DuplicateTool,
        ToolsetBuilder.init(&profile, .review).withTools(&preset_duplicate).build(std.testing.allocator),
    );
}

test "ToolsetBuilder 诊断可选 grep 缺失并拒绝必需 shell 缺失" {
    var review_profile: PlatformProfile = .{
        .arena = .init(std.testing.allocator),
        .os = .android,
        .bash = .{ .executable = "/system/bin/sh", .interpreter = .posix },
        .pwsh = null,
        .grep_available = false,
    };
    defer review_profile.deinit();
    var review = try ToolsetBuilder.init(&review_profile, .review).build(std.testing.allocator);
    defer review.deinit();

    try std.testing.expectEqual(@as(usize, 1), review.tools.len);
    try std.testing.expectEqual(Diagnostic.grep_unavailable, review.diagnostics[0]);

    var no_shell: PlatformProfile = .{
        .arena = .init(std.testing.allocator),
        .os = .windows,
        .bash = null,
        .pwsh = null,
        .grep_available = true,
    };
    defer no_shell.deinit();
    try std.testing.expectError(
        error.BashUnavailable,
        ToolsetBuilder.init(&no_shell, .coding).build(std.testing.allocator),
    );

    var review_without_shell = try ToolsetBuilder.init(&no_shell, .review).build(std.testing.allocator);
    defer review_without_shell.deinit();
    const review_no_grep: usize = if (tools_module.find("grep") != null) 2 else 1;
    try std.testing.expectEqual(review_no_grep, review_without_shell.tools.len);
}

test "Windows coding-pwsh 使用 Builder 持有的 PowerShell 路径" {
    var profile = try makeProfile(std.testing.allocator, "test-bash");
    var profile_alive = true;
    defer if (profile_alive) profile.deinit();

    profile.os = .windows;
    profile.pwsh = .{
        .executable = try profile.arena.allocator().dupe(u8, "C:\\Program Files\\PowerShell\\7\\pwsh.exe"),
        .interpreter = .powershell,
    };
    var built = try ToolsetBuilder.init(&profile, UsagePreset.initial(profile.os, profile.pwsh != null)).build(std.testing.allocator);
    defer built.deinit();
    profile.deinit();
    profile_alive = false;

    try std.testing.expectEqual(UsagePreset.coding_pwsh, UsagePreset.initial(.windows, true));
    const expected_len: usize = if (tools_module.find("grep") != null) 4 else 3;
    try std.testing.expectEqual(expected_len, built.tools.len);
    const shell_index = built.tools.len - 1;
    try std.testing.expectEqualStrings("pwsh", built.tools[shell_index].name);
    const context: *const shell.Executable = @ptrCast(@alignCast(built.tools[shell_index].context.?));
    try std.testing.expectEqualStrings("C:\\Program Files\\PowerShell\\7\\pwsh.exe", context.executable);
}

test "coding-pwsh 在 PowerShell 缺失时返回明确错误" {
    var profile = try makeProfile(std.testing.allocator, "test-bash");
    defer profile.deinit();

    profile.os = .windows;
    profile.pwsh = null;
    try std.testing.expectError(
        error.PowerShellUnavailable,
        ToolsetBuilder.init(&profile, .coding_pwsh).build(std.testing.allocator),
    );
}

fn checkBuildAllocations(allocator: std.mem.Allocator, profile: *const PlatformProfile) !void {
    var built = try ToolsetBuilder.init(profile, .coding).build(allocator);
    defer built.deinit();

    const expected_len: usize = if (tools_module.find("grep") != null) 4 else 3;
    try std.testing.expectEqual(expected_len, built.tools.len);
}

test "ToolsetBuilder 在分配失败时释放全部部分结果" {
    var profile = try makeProfile(std.testing.allocator, "test-bash");
    defer profile.deinit();

    try std.testing.checkAllAllocationFailures(std.testing.allocator, checkBuildAllocations, .{&profile});
}
