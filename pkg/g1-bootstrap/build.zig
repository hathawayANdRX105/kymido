const std = @import("std");

/// bootstrap 提供进程启动装配入口；模块由组合方注入，避免 bootstrap 反向
/// 依赖具体 app。
pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    f: anytype,
) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "config", .module = f.config }},
    });
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const core = b.dependency("foundation", .{
        .target = target,
        .optimize = optimize,
    });
    const module = b.createModule(.{
        .root_source_file = b.path("src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "config", .module = core.module("config") }},
    });
    // 独立构建时同样对外暴露模块名，供 apps 以 dependency 方式取用。
    b.modules.put(b.graph.arena, "process_config", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test bootstrap process config").dependOn(&b.addRunArtifact(tests).step);
}
