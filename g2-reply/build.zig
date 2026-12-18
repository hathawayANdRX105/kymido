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
