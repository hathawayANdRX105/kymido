const std = @import("std");

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    f: anytype,
    dto: *std.Build.Module,
    gateway_core: *std.Build.Module,
    gateway_control_wire: *std.Build.Module,
    gateway_assembly: *std.Build.Module,
    gateway_host: *std.Build.Module,
    gateway_gate: *std.Build.Module,
    http_serve: *std.Build.Module,
) *std.Build.Module {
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
            .{ .name = "config", .module = f.config },
            .{ .name = "helper", .module = f.helper },
            .{ .name = "db_row_values", .module = f.db_row_values },
            .{ .name = "route", .module = f.route },
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_control_wire", .module = gateway_control_wire },
            .{ .name = "gateway_assembly", .module = gateway_assembly },
            .{ .name = "gateway_host", .module = gateway_host },
            .{ .name = "gateway_gate", .module = gateway_gate },
            .{ .name = "http_serve", .module = http_serve },
        },
    });
}

/// 独立构建入口：发布管理面模块给以 dependency 方式引用本包的产品。
pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const foundation = b.dependency("foundation", .{ .target = target, .optimize = optimize });
    const gateway = b.dependency("gateway", .{ .target = target, .optimize = optimize });
    const f = .{
        .core = foundation.module("core"),
        .dto = foundation.module("dto"),
        .db = foundation.module("db"),
        .db_runtime = foundation.module("db_runtime"),
        .migration = foundation.module("migration"),
        .config = foundation.module("config"),
        .helper = foundation.module("helper"),
        .db_row_values = foundation.module("db_row_values"),
        .route = foundation.module("route"),
    };
    const module = create(
        b,
        b.path("."),
        target,
        optimize,
        f,
        foundation.module("dto"),
        gateway.module("gateway_core"),
        gateway.module("gateway_control_wire"),
        gateway.module("gateway_assembly"),
        gateway.module("gateway_host"),
        gateway.module("gateway_gate"),
        foundation.module("http_serve"),
    );
    b.modules.put(b.graph.arena, "reply", module) catch @panic("OOM");
}
