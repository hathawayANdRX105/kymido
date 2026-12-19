const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    harness_types: *std.Build.Module,
    foundation_sqlite: *std.Build.Module,
) *std.Build.Module {
    const migrations = b.createModule(.{
        .root_source_file = source.path(b, "src/migrations.zig"),
        .target = target,
        .optimize = optimize,
    });
    const module = b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness_types", .module = harness_types },
            .{ .name = "harness_migrations", .module = migrations },
            .{ .name = "foundation_sqlite", .module = foundation_sqlite },
        },
    });
    module.linkSystemLibrary("sqlite3", .{});
    module.linkSystemLibrary("zstd", .{});
    return module;
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const foundation = b.dependency("foundation", .{ .target = target, .optimize = optimize });
    const types = b.dependency("harness_types", .{ .target = target, .optimize = optimize });
    const module = create(b, b.path("."), target, optimize, types.module("harness_types"), foundation.module("foundation_sqlite"));
    b.modules.put(b.graph.arena, "harness_storage", module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = module });
    b.step("test", "Test harness storage").dependOn(&b.addRunArtifact(tests).step);
}
