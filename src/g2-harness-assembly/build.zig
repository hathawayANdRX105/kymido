const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    harness_types: *std.Build.Module,
    harness_tools: *std.Build.Module,
) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness_types", .module = harness_types },
            .{ .name = "harness_tools", .module = harness_tools },
        },
    });
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const types = b.dependency("harness_types", .{ .target = target, .optimize = optimize });
    const tools = b.dependency("harness_tools", .{ .target = target, .optimize = optimize });
    const module = create(b, b.path("."), target, optimize, types.module("harness_types"), tools.module("harness_tools"));
    b.modules.put(b.graph.arena, "harness_assembly", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test harness assembly").dependOn(&b.addRunArtifact(tests).step);
}
