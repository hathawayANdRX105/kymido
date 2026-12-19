const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    harness_types: *std.Build.Module,
    harness_context: *std.Build.Module,
    harness_storage: *std.Build.Module,
) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness_types", .module = harness_types },
            .{ .name = "harness_context", .module = harness_context },
            .{ .name = "harness_storage", .module = harness_storage },
        },
    });
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const types = b.dependency("harness_types", .{ .target = target, .optimize = optimize });
    const context = b.dependency("harness_context", .{ .target = target, .optimize = optimize });
    const storage = b.dependency("harness_storage", .{ .target = target, .optimize = optimize });
    const module = create(b, b.path("."), target, optimize, types.module("harness_types"), context.module("harness_context"), storage.module("harness_storage"));
    b.modules.put(b.graph.arena, "harness_runtime", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test harness runtime").dependOn(&b.addRunArtifact(tests).step);
}
