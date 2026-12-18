const std = @import("std");

pub fn create(b: *std.Build, source: std.Build.LazyPath, target: std.Build.ResolvedTarget, optimize: std.builtin.OptimizeMode, f: anytype, dto: *std.Build.Module) *std.Build.Module {
    const migrations = b.createModule(.{
        .root_source_file = source.path(b, "src/migrations.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "migration", .module = f.migration }},
    });
    return b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = f.core },
            .{ .name = "dto", .module = dto },
            .{ .name = "db", .module = f.db },
            .{ .name = "db_runtime", .module = f.db_runtime },
            .{ .name = "migration", .module = f.migration },
            .{ .name = "migrations", .module = migrations },
            .{ .name = "route", .module = f.route },
        },
    });
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const engine = b.option([]const u8, "engine", "Storage engine") orelse "sqlite";
    const dep = b.dependency("foundation", .{ .target = target, .optimize = optimize, .engine = engine });
    const dto_module = dep.module("dto");
    const f = .{
        .core = dep.module("core"),
        .dto = dto_module,
        .db = dep.module("db"),
        .db_runtime = dep.module("db_runtime"),
        .migration = dep.module("migration"),
        .route = dep.module("route"),
    };
    const presets = create(b, b.path("."), target, optimize, f, dto_module);
    b.modules.put(b.graph.arena, "presets", presets) catch @panic("OOM");
    const bootstrap = b.createModule(.{
        .root_source_file = b.path("src/test_bootstrap.zig"),
        .target = target,
        .imports = &.{
            .{ .name = "presets", .module = presets },
            .{ .name = "db_runtime", .module = f.db_runtime },
        },
    });
    presets.addImport("test_bootstrap", bootstrap);
    const tests = b.addTest(.{ .root_module = presets });
    b.step("test", "Test generic presets storage").dependOn(&b.addRunArtifact(tests).step);
}
