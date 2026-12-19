const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    harness_types: *std.Build.Module,
    harness_context: *std.Build.Module,
    gateway_assembly: *std.Build.Module,
) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/model.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness_types", .module = harness_types },
            .{ .name = "harness_context", .module = harness_context },
            .{ .name = "gateway_assembly", .module = gateway_assembly },
        },
    });
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const types = b.dependency("harness_types", .{ .target = target, .optimize = optimize });
    const context = b.dependency("harness_context", .{ .target = target, .optimize = optimize });
    const gateway = b.dependency("gateway", .{ .target = target, .optimize = optimize });
    const module = create(b, b.path("."), target, optimize, types.module("harness_types"), context.module("harness_context"), gateway.module("gateway_assembly"));
    b.modules.put(b.graph.arena, "harness_model", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test harness model client").dependOn(&b.addRunArtifact(tests).step);
}
