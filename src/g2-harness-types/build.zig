const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
    });
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const module = create(b, b.path("."), target, optimize);
    b.modules.put(b.graph.arena, "harness_types", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test harness shared types").dependOn(&b.addRunArtifact(tests).step);
}
