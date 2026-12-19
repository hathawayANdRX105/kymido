const std = @import("std");

/// mobile 产品：独立 zig 项目，也是产品入口。
///
/// 一个可执行文件多种角色（serve/http/harness/gateway）。依赖全部走包清单：
/// foundation（g0-core）、bootstrap、gateway、reply、presets、harness。
/// 根构建（仓库根 build.zig）用同一份源码安装全部产品。
pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});

    const foundation = b.dependency("foundation", .{ .target = target, .optimize = optimize });
    const bootstrap = b.dependency("bootstrap", .{ .target = target, .optimize = optimize });
    const gateway = b.dependency("gateway", .{ .target = target, .optimize = optimize });
    const reply_pkg = b.dependency("reply", .{ .target = target, .optimize = optimize });
    const presets_pkg = b.dependency("presets", .{ .target = target, .optimize = optimize });
    const harness_pkg = b.dependency("harness", .{ .target = target, .optimize = optimize });
    const harness_http_pkg = b.dependency("harness_http", .{ .target = target, .optimize = optimize });
    const harness_tools_pkg = b.dependency("harness_tools", .{ .target = target, .optimize = optimize });

    const reply = reply_pkg.module("reply");
    const presets = presets_pkg.module("presets");
    const harness = harness_http_pkg.module("harness");
    const harness_extension = harness_http_pkg.module("harness_extension");
    const harness_native = harness_pkg.module("mi_harness");

    // 产品自己的 schema 选择：reply + presets 两个账本。
    const schema_module = b.createModule(.{
        .root_source_file = b.path("src/schema.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "db", .module = foundation.module("db") },
            .{ .name = "db_runtime", .module = foundation.module("db_runtime") },
            .{ .name = "migration", .module = foundation.module("migration") },
            .{ .name = "reply", .module = reply },
            .{ .name = "presets", .module = presets },
        },
    });

    const exe_module = b.createModule(.{
        .root_source_file = b.path("src/main.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "config", .module = foundation.module("config") },
            .{ .name = "process_config", .module = bootstrap.module("process_config") },
            .{ .name = "db", .module = foundation.module("db") },
            .{ .name = "db_runtime", .module = foundation.module("db_runtime") },
            .{ .name = "route", .module = foundation.module("route") },
            .{ .name = "http", .module = foundation.module("http_pipeline") },
            .{ .name = "http_serve", .module = foundation.module("http_serve") },
            .{ .name = "reply", .module = reply },
            .{ .name = "presets", .module = presets },
            .{ .name = "server_schema", .module = schema_module },
            .{ .name = "harness", .module = harness },
            .{ .name = "harness_native", .module = harness_native },
            .{ .name = "harness_extension", .module = harness_extension },
            .{ .name = "gateway_host", .module = gateway.module("gateway_host") },
        },
    });

    const exe = b.addExecutable(.{ .name = "kymido-mobile", .root_module = exe_module });
    // harness 的 ripgrep 静态库由它自己的 cargo step 构建（若该平台支持）。
    if (harness_tools_pkg.builder.top_level_steps.get("grep")) |grep| exe.step.dependOn(&grep.step);
    b.installArtifact(exe);

    const tests = b.addTest(.{ .root_module = schema_module });
    b.step("test", "Check this app's schema selection").dependOn(&b.addRunArtifact(tests).step);
}
