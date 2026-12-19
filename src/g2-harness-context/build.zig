const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    harness_types: *std.Build.Module,
) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "harness_types", .module = harness_types }},
    });
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const types = b.dependency("harness_types", .{ .target = target, .optimize = optimize });
    const module = create(b, b.path("."), target, optimize, types.module("harness_types"));
    b.modules.put(b.graph.arena, "harness_context", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test harness context").dependOn(&b.addRunArtifact(tests).step);
}
