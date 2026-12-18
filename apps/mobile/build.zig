const std = @import("std");

/// dev 应用：独立 zig 项目。
///
/// 依赖只走包清单（core、integrations、bootstrap、harness），
/// 与仓库根构建共用同一份源码；根构建仍统一安装全部产品。
pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const core = b.dependency("foundation", .{ .target = target, .optimize = optimize, .engine = .sqlite });
    const bootstrap = b.dependency("bootstrap", .{ .target = target, .optimize = optimize });
    const integrations = b.dependency("integrations", .{ .target = target, .optimize = optimize });
    const pkg_user = b.dependency("user", .{ .target = target, .optimize = optimize, .engine = .sqlite });
    const pkg_reply = b.dependency("reply", .{ .target = target, .optimize = optimize, .engine = .sqlite });
    const pkg_billing = b.dependency("billing", .{ .target = target, .optimize = optimize, .engine = .sqlite });
    const pkg_system = b.dependency("system", .{ .target = target, .optimize = optimize, .engine = .sqlite });
    const pkg_forum = b.dependency("forum", .{ .target = target, .optimize = optimize, .engine = .sqlite });
    const harness_pkg = b.dependency("harness", .{ .target = target, .optimize = optimize, .engine = .sqlite });
    // ripgrep 静态库由 harness 包构建时产出（cargo），链接该模块的产物自动依赖它。
    const harness = harness_pkg.module("harness");
    const harness_extension = harness_pkg.module("harness_extension");
    const harness_native = harness_pkg.module("mi_harness");
    const user = pkg_user.module("user");
    const reply = pkg_reply.module("reply");
    const billing = pkg_billing.module("billing");
    const system = pkg_system.module("system");
    const forum = pkg_forum.module("forum");
    // 产品共用装配：server_app 由 apps/server 提供，各 app 只挑自己的域。
    const schema_module = b.createModule(.{
        .root_source_file = b.path("../server/src/schema.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "db", .module = core.module("db") },
            .{ .name = "db_runtime", .module = core.module("db_runtime") },
            .{ .name = "migration", .module = core.module("migration") },
            .{ .name = "user", .module = user },
            .{ .name = "reply", .module = reply },
            .{ .name = "billing", .module = billing },
            .{ .name = "system", .module = system },
            .{ .name = "forum", .module = forum },
            .{ .name = "user", .module = user },
            .{ .name = "reply", .module = reply },
            .{ .name = "billing", .module = billing },
            .{ .name = "system", .module = system },
            .{ .name = "forum", .module = forum },
        },
    });
    const domains_module = b.createModule(.{
        .root_source_file = b.path("src/domains.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "config", .module = core.module("config") },
            .{ .name = "route", .module = core.module("route") },
            .{ .name = "user", .module = user },
            .{ .name = "reply", .module = reply },
            .{ .name = "billing", .module = billing },
            .{ .name = "system", .module = system },
            .{ .name = "forum", .module = forum },
            .{ .name = "harness", .module = harness },
        },
    });
    b.step("test", "Check this app's domain table").dependOn(&b.addRunArtifact(b.addTest(.{ .root_module = domains_module })).step);

    const app_module = b.createModule(.{
        .root_source_file = b.path("../server/src/app.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "config", .module = core.module("config") },
            .{ .name = "route", .module = core.module("route") },
            .{ .name = "db", .module = core.module("db") },
            .{ .name = "db_runtime", .module = core.module("db_runtime") },
            .{ .name = "bootstrap", .module = bootstrap.module("process_config") },
            .{ .name = "http", .module = core.module("http_pipeline") },
            .{ .name = "server_schema", .module = schema_module },
            .{ .name = "http_auth", .module = integrations.module("http_auth") },
            .{ .name = "domain_links", .module = integrations.module("domain_links") },
            .{ .name = "user_reply", .module = integrations.module("user_reply") },
            .{ .name = "user", .module = user },
            .{ .name = "reply", .module = reply },
            .{ .name = "billing", .module = billing },
            .{ .name = "system", .module = system },
            .{ .name = "forum", .module = forum },
        },
    });
    const exe_module = b.createModule(.{
        .root_source_file = b.path("src/main.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "config", .module = core.module("config") },
            .{ .name = "route", .module = core.module("route") },
            .{ .name = "process_config", .module = bootstrap.module("process_config") },
            .{ .name = "domains", .module = domains_module },
            .{ .name = "server_app", .module = app_module },
            .{ .name = "billing", .module = billing },
            .{ .name = "forum", .module = forum },
            .{ .name = "reply", .module = reply },
            .{ .name = "system", .module = system },
            .{ .name = "user", .module = user },

            .{ .name = "harness_native", .module = harness_native },
            .{ .name = "harness", .module = harness },
            .{ .name = "harness_extension", .module = harness_extension },
            .{ .name = "db", .module = core.module("db") },
            .{ .name = "db_runtime", .module = core.module("db_runtime") },
        },
    });
    const exe = b.addExecutable(.{ .name = "kymido-dev", .root_module = exe_module });
    b.installArtifact(exe);
}
