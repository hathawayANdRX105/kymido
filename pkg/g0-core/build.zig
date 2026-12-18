const std = @import("std");

pub const Engine = enum { sqlite };
pub const Modules = struct {
    core: *std.Build.Module,
    db: *std.Build.Module,
    db_runtime: *std.Build.Module,
    migration: *std.Build.Module,
    config: *std.Build.Module,
    helper: *std.Build.Module,
    dto: *std.Build.Module,
    db_row_values: *std.Build.Module,
    route: *std.Build.Module,
    http_serve: *std.Build.Module,
    http_router: *std.Build.Module,
    foundation_sqlite: *std.Build.Module,
    http_pipeline: *std.Build.Module,
};

/// 单独构造 core：dto 依赖它，而 dto 又要在 create 时注入，
/// 组合方因此先取这一份 core，保证二进制里只有一份类型。
pub fn createCore(b: *std.Build, source: std.Build.LazyPath, target: std.Build.ResolvedTarget, optimize: std.builtin.OptimizeMode) *std.Build.Module {
    return b.createModule(.{ .root_source_file = source.path(b, "src/core.zig"), .target = target, .optimize = optimize });
}

/// 线上形状：只依赖 core。跨域契约因此留在 core，业务包共用同一实例。
pub fn createDto(b: *std.Build, source: std.Build.LazyPath, target: std.Build.ResolvedTarget, optimize: std.builtin.OptimizeMode, core: *std.Build.Module) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/dto.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "core", .module = core }},
    });
}

/// mi-http 源码镜像：`http_serve` 与 `http_router` 两个模块的唯一来源。
/// vendored 而不是 URL+hash 依赖，应用构建因此不依赖网络；升级只覆盖
/// `src/http/vendor/` 并改这里的基线注释。
pub const HttpModules = struct {
    http_serve: *std.Build.Module,
    http_router: *std.Build.Module,
};

pub fn createHttp(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    httpx: *std.Build.Module,
) HttpModules {
    const vendor = b.pathJoin(&.{ "src", "http", "vendor" });
    const protocol = b.createModule(.{
        .root_source_file = source.path(b, b.fmt("{s}/protocol.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
    });
    const middleware = b.createModule(.{
        .root_source_file = source.path(b, b.fmt("{s}/middleware/root.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
    });
    middleware.addImport("protocol", protocol);
    const http_serve = b.createModule(.{
        .root_source_file = source.path(b, b.fmt("{s}/serve.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "httpx", .module = httpx },
            .{ .name = "protocol", .module = protocol },
            .{ .name = "middleware", .module = middleware },
        },
    });
    const http_router = b.createModule(.{
        .root_source_file = source.path(b, b.fmt("{s}/router.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
    });
    return .{ .http_serve = http_serve, .http_router = http_router };
}

/// 共享模块实例由组合方持有，避免同一二进制出现两套 DB 类型。
pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    engine: Engine,
    http_serve: *std.Build.Module,
    http_router: *std.Build.Module,
    /// 组合方已建的 core 实例；null 时由本函数创建。
    existing_dto: ?*std.Build.Module,
) Modules {
    const core = createCore(b, source, target, optimize);
    const foundation_sqlite = b.createModule(.{
        .root_source_file = source.path(b, "src/db/sqlite_connection.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
    });
    foundation_sqlite.linkSystemLibrary("sqlite3", .{});
    const db = b.createModule(.{
        .root_source_file = source.path(b, "src/db/root.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "foundation_sqlite", .module = foundation_sqlite },
        },
    });
    db.linkSystemLibrary("sqlite3", .{});
    const options = b.addOptions();
    options.addOption([]const u8, "engine", @tagName(engine));
    db.addOptions("build_options", options);
    const db_runtime = b.createModule(.{
        .root_source_file = source.path(b, "src/db/runtime.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const migration = b.createModule(.{
        .root_source_file = source.path(b, "src/db/migration.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const config = b.createModule(.{
        .root_source_file = source.path(b, "src/config.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{ .{ .name = "core", .module = core }, .{ .name = "db", .module = db } },
    });
    const helper = b.createModule(.{
        .root_source_file = source.path(b, "src/helper/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const db_row_values = b.createModule(.{
        .root_source_file = source.path(b, "src/db/row_values.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const route = b.createModule(.{
        .root_source_file = source.path(b, "src/route.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "db", .module = db },
            .{ .name = "http_router", .module = http_router },
        },
    });
    const dto = existing_dto orelse createDto(b, source, target, optimize, core);
    const http_pipeline = b.createModule(.{
        .root_source_file = source.path(b, "src/http/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "db", .module = db },
            .{ .name = "db_runtime", .module = db_runtime },
            .{ .name = "config", .module = config },
            .{ .name = "route", .module = route },
            .{ .name = "http_serve", .module = http_serve },
        },
    });
    return .{
        .core = core,
        .db = db,
        .db_runtime = db_runtime,
        .migration = migration,
        .config = config,
        .helper = helper,
        .dto = dto,
        .db_row_values = db_row_values,
        .route = route,
        .http_serve = http_serve,
        .http_router = http_router,
        .foundation_sqlite = foundation_sqlite,
        .http_pipeline = http_pipeline,
    };
}

pub fn publish(b: *std.Build, modules: Modules) void {
    inline for (@typeInfo(Modules).@"struct".field_names) |field_name| {
        b.modules.put(b.graph.arena, field_name, @field(modules, field_name)) catch @panic("OOM");
    }
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const engine = b.option(Engine, "engine", "Storage engine") orelse .sqlite;
    const httpx = b.dependency("httpx", .{ .target = target, .optimize = optimize }).module("httpx");
    const http = createHttp(b, b.path("."), target, optimize, httpx);
    const modules = create(b, b.path("."), target, optimize, engine, http.http_serve, http.http_router, null);
    publish(b, modules);
    const test_step = b.step("test", "Test shared database and value contracts");
    inline for (@typeInfo(Modules).@"struct".field_names) |field_name| {
        const tests = b.addTest(.{ .root_module = @field(modules, field_name) });
        test_step.dependOn(&b.addRunArtifact(tests).step);
    }
}
