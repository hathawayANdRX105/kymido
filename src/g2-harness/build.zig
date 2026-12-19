const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    harness_types: *std.Build.Module,
    harness_model: *std.Build.Module,
    harness_runtime: *std.Build.Module,
    harness_context: *std.Build.Module,
    harness_storage: *std.Build.Module,
    harness_tools: *std.Build.Module,
    harness_assembly: *std.Build.Module,
    harness_config: *std.Build.Module,
) *std.Build.Module {
    const module = b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness_types", .module = harness_types },
            .{ .name = "harness_model", .module = harness_model },
            .{ .name = "harness_runtime", .module = harness_runtime },
            .{ .name = "harness_context", .module = harness_context },
            .{ .name = "harness_storage", .module = harness_storage },
            .{ .name = "harness_tools", .module = harness_tools },
            .{ .name = "harness_assembly", .module = harness_assembly },
            .{ .name = "harness_config", .module = harness_config },
        },
    });
    return module;
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const types = b.dependency("harness_types", .{ .target = target, .optimize = optimize });
    const model = b.dependency("harness_model", .{ .target = target, .optimize = optimize });
    const runtime = b.dependency("harness_runtime", .{ .target = target, .optimize = optimize });
    const context = b.dependency("harness_context", .{ .target = target, .optimize = optimize });
    const storage = b.dependency("harness_storage", .{ .target = target, .optimize = optimize });
    const tools = b.dependency("harness_tools", .{ .target = target, .optimize = optimize });
    const assembly = b.dependency("harness_assembly", .{ .target = target, .optimize = optimize });
    const config = b.dependency("harness_config", .{ .target = target, .optimize = optimize });
    const module = create(
        b,
        b.path("."),
        target,
        optimize,
        types.module("harness_types"),
        model.module("harness_model"),
        runtime.module("harness_runtime"),
        context.module("harness_context"),
        storage.module("harness_storage"),
        tools.module("harness_tools"),
        assembly.module("harness_assembly"),
        config.module("harness_config"),
    );
    b.modules.put(b.graph.arena, "mi_harness", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test harness entry").dependOn(&b.addRunArtifact(tests).step);
}
