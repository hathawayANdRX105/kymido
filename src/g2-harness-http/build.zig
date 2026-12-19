const std = @import("std");

pub const Modules = struct {
    adapter: *std.Build.Module,
    extension: *std.Build.Module,
};

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    mi_harness: *std.Build.Module,
    dto: *std.Build.Module,
    route: *std.Build.Module,
) Modules {
    const adapter = b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "mi_harness", .module = mi_harness },
            .{ .name = "dto", .module = dto },
            .{ .name = "route", .module = route },
        },
    });
    const extension = b.createModule(.{
        .root_source_file = source.path(b, "src/extension.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness", .module = adapter },
            .{ .name = "route", .module = route },
            .{ .name = "dto", .module = dto },
        },
    });
    return .{ .adapter = adapter, .extension = extension };
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const foundation = b.dependency("foundation", .{ .target = target, .optimize = optimize });
    const harness = b.dependency("harness", .{ .target = target, .optimize = optimize });
    const modules = create(
        b,
        b.path("."),
        target,
        optimize,
        harness.module("mi_harness"),
        foundation.module("dto"),
        foundation.module("route"),
    );
    b.modules.put(b.graph.arena, "harness", modules.adapter) catch @panic("OOM");
    b.modules.put(b.graph.arena, "harness_extension", modules.extension) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = modules.extension });
    b.step("test", "Test harness HTTP adapter").dependOn(&b.addRunArtifact(tests).step);
}
