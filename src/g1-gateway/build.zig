const std = @import("std");

/// 网关数据面模块图：与 mi-gateway 上游 `build.zig` 的分层一一对应，
/// 只把 mi-http 的 `http_serve` 换成 core 提供的同名模块。
///
/// 网关是纯引擎（g1 层）：不依赖数据库、路由或业务包；由 reply 的内嵌胶水
/// （`g2-model-reply` 管理面 + `g2-harness`）在同一进程内装配。
pub const GatewayModules = struct {
    core: *std.Build.Module,
    catalog_wire: *std.Build.Module,
    host: *std.Build.Module,
    dispatch: *std.Build.Module,
    assembly: *std.Build.Module,
    gate: *std.Build.Module,
    forward: *std.Build.Module,
};

pub fn createGateway(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    http_serve: *std.Build.Module,
) GatewayModules {
    const gateway_core = b.createModule(.{
        .root_source_file = source.path(b, "src/core/root.zig"),
        .target = target,
        .optimize = optimize,
    });
    // 管理面与内嵌网关共用的目录记录契约（纯数据形状，不承载 HTTP）。
    const gateway_catalog_wire = b.createModule(.{
        .root_source_file = source.path(b, "src/host/catalog_wire.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "gateway_core", .module = gateway_core }},
    });
    const gateway_cache = b.createModule(.{
        .root_source_file = source.path(b, "src/cache/root.zig"),
        .target = target,
        .optimize = optimize,
    });
    const gateway_security = b.createModule(.{
        .root_source_file = source.path(b, "src/security/root.zig"),
        .target = target,
        .optimize = optimize,
    });
    const gateway_proxy = b.createModule(.{
        .root_source_file = source.path(b, "src/proxy/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
        },
    });
    const gateway_metering = b.createModule(.{
        .root_source_file = source.path(b, "src/metering/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "gateway_core", .module = gateway_core }},
    });
    const gateway_pipeline = b.createModule(.{
        .root_source_file = source.path(b, "src/pipeline/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "gateway_core", .module = gateway_core }},
    });
    const gateway_gate = b.createModule(.{
        .root_source_file = source.path(b, "src/gate/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_pipeline", .module = gateway_pipeline },
            .{ .name = "gateway_metering", .module = gateway_metering },
        },
    });
    const gateway_dispatch = b.createModule(.{
        .root_source_file = source.path(b, "src/dispatch/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_pipeline", .module = gateway_pipeline },
            .{ .name = "gateway_gate", .module = gateway_gate },
            .{ .name = "gateway_cache", .module = gateway_cache },
            .{ .name = "gateway_metering", .module = gateway_metering },
        },
    });
    const gateway_protocol_bridge = b.createModule(.{
        .root_source_file = source.path(b, "src/protocol-bridge/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_pipeline", .module = gateway_pipeline },
        },
    });
    const gateway_forward = b.createModule(.{
        .root_source_file = source.path(b, "src/forward/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_pipeline", .module = gateway_pipeline },
            .{ .name = "gateway_dispatch", .module = gateway_dispatch },
            .{ .name = "gateway_gate", .module = gateway_gate },
            .{ .name = "gateway_metering", .module = gateway_metering },
            .{ .name = "gateway_protocol_bridge", .module = gateway_protocol_bridge },
        },
    });

    // 装配层：进程使用的聚合模块。它引用所有引擎；
    // 没有任何模块反向引用它。
    const gateway_assembly = b.createModule(.{
        .root_source_file = source.path(b, "src/assembly/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_cache", .module = gateway_cache },
            .{ .name = "gateway_security", .module = gateway_security },
            .{ .name = "gateway_metering", .module = gateway_metering },
            .{ .name = "gateway_pipeline", .module = gateway_pipeline },
            .{ .name = "gateway_gate", .module = gateway_gate },
            .{ .name = "gateway_dispatch", .module = gateway_dispatch },
            .{ .name = "gateway_protocol_bridge", .module = gateway_protocol_bridge },
            .{ .name = "gateway_forward", .module = gateway_forward },
            .{ .name = "gateway_proxy", .module = gateway_proxy },
        },
    });

    const gateway_host = b.createModule(.{
        .root_source_file = source.path(b, "src/host/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_assembly", .module = gateway_assembly },
            .{ .name = "gateway_catalog_wire", .module = gateway_catalog_wire },
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_gate", .module = gateway_gate },
            .{ .name = "http_serve", .module = http_serve },
        },
    });

    return .{
        .core = gateway_core,
        .catalog_wire = gateway_catalog_wire,
        .host = gateway_host,
        .dispatch = gateway_dispatch,
        .assembly = gateway_assembly,
        .gate = gateway_gate,
        .forward = gateway_forward,
    };
}

/// 独立构建入口：把网关模块发布给以 dependency 方式引用本包的产品。
pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const foundation = b.dependency("foundation", .{ .target = target, .optimize = optimize });
    const modules = createGateway(b, b.path("."), target, optimize, foundation.module("http_serve"));
    b.modules.put(b.graph.arena, "gateway_core", modules.core) catch @panic("OOM");
    b.modules.put(b.graph.arena, "gateway_catalog_wire", modules.catalog_wire) catch @panic("OOM");
    b.modules.put(b.graph.arena, "gateway_host", modules.host) catch @panic("OOM");
    b.modules.put(b.graph.arena, "gateway_dispatch", modules.dispatch) catch @panic("OOM");
    b.modules.put(b.graph.arena, "gateway_assembly", modules.assembly) catch @panic("OOM");
    b.modules.put(b.graph.arena, "gateway_gate", modules.gate) catch @panic("OOM");
    b.modules.put(b.graph.arena, "gateway_forward", modules.forward) catch @panic("OOM");
}
