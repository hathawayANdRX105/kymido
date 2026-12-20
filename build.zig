const std = @import("std");

/// 单一根构建：src/ 下每个目录只是一个 module，不再是独立 Zig 项目。
/// 所有外部依赖只在根 build.zig.zon 声明；各模块通过 b.createModule 显式装配，
/// 同一模块实例在整张图里只创建一次，保证类型身份一致。
const Engine = enum { sqlite };
const Product = enum { mobile, all };

const IntegrationGrep = struct {
    archive: std.Build.LazyPath,
    step: *std.Build.Step,
};

fn supportsGrep(target: std.Target) bool {
    return switch (target.os.tag) {
        .linux => !target.abi.isAndroid(),
        .macos, .windows => true,
        else => false,
    };
}

fn rustTargetTriple(target: std.Target) []const u8 {
    return switch (target.os.tag) {
        .macos => switch (target.cpu.arch) {
            .x86_64 => "x86_64-apple-darwin",
            .aarch64 => "aarch64-apple-darwin",
            else => @panic("embedded grep supports x86_64 and aarch64 macOS targets"),
        },
        .windows => switch (target.cpu.arch) {
            .x86_64 => switch (target.abi) {
                .msvc => "x86_64-pc-windows-msvc",
                .gnu => "x86_64-pc-windows-gnu",
                else => @panic("embedded grep requires the Windows MSVC or GNU ABI"),
            },
            .aarch64 => switch (target.abi) {
                .msvc => "aarch64-pc-windows-msvc",
                else => @panic("embedded grep requires the Windows MSVC ABI"),
            },
            else => @panic("embedded grep supports x86_64 and aarch64 Windows targets"),
        },
        .linux => switch (target.cpu.arch) {
            .x86_64 => switch (target.abi) {
                .gnu => "x86_64-unknown-linux-gnu",
                .musl => "x86_64-unknown-linux-musl",
                else => @panic("embedded grep requires the Linux GNU or musl ABI"),
            },
            .aarch64 => switch (target.abi) {
                .gnu => "aarch64-unknown-linux-gnu",
                .musl => "aarch64-unknown-linux-musl",
                else => @panic("embedded grep requires the Linux GNU or musl ABI"),
            },
            else => @panic("embedded grep supports x86_64 and aarch64 Linux targets"),
        },
        else => @panic("embedded grep currently supports desktop Linux, macOS and Windows targets"),
    };
}

fn rustArchiveName(target: std.Target) []const u8 {
    return if (target.os.tag == .windows and target.abi == .msvc)
        "mi_harness_grep_ffi.lib"
    else
        "libmi_harness_grep_ffi.a";
}

fn buildGrepIntegration(b: *std.Build, source: std.Build.LazyPath, target: std.Build.ResolvedTarget, optimize: std.builtin.OptimizeMode) IntegrationGrep {
    const triple = rustTargetTriple(target.result);
    const archive_name = rustArchiveName(target.result);
    const release = optimize != .debug;
    const build_step = b.addSystemCommand(&.{ "cargo", "build", "--locked", "--target", triple, "--target-dir", "target" });
    build_step.setCwd(source.path(b, "integration/grep"));
    build_step.addFileInput(source.path(b, "integration/grep/Cargo.toml"));
    build_step.addFileInput(source.path(b, "integration/grep/Cargo.lock"));
    build_step.addFileInput(source.path(b, "integration/grep/src/lib.rs"));
    if (release) build_step.addArg("--release");
    return .{
        .archive = source.path(b, b.fmt("integration/grep/target/{s}/{s}/{s}", .{ triple, if (release) "release" else "debug", archive_name })),
        .step = &build_step.step,
    };
}

fn linkGrepIntegration(module: *std.Build.Module, target: std.Target, archive: std.Build.LazyPath) void {
    module.addObjectFile(archive);
    if (target.os.tag == .linux) {
        module.linkSystemLibrary("m", .{});
        module.linkSystemLibrary("pthread", .{});
        module.linkSystemLibrary("dl", .{});
        if (target.abi == .gnu) module.linkSystemLibrary("gcc_s", .{});
    }
    if (target.os.tag.isDarwin()) {
        module.linkSystemLibrary("iconv", .{});
        module.linkSystemLibrary("resolv", .{});
    }
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const engine = b.option(Engine, "engine", "Storage engine") orelse .sqlite;
    const product = b.option(Product, "app", "Product to install") orelse .all;
    const filter = b.option([]const u8, "test-filter", "Only run matching tests");
    var filter_buf: [1][]const u8 = undefined;
    const filters: []const []const u8 = if (filter) |text| blk: {
        filter_buf[0] = text;
        break :blk &filter_buf;
    } else &.{};

    const httpx = b.dependency("httpx", .{ .target = target, .optimize = optimize }).module("httpx");

    // ── g0-core：共享基础层 ───────────────────────────────────────────────
    const core = b.createModule(.{
        .root_source_file = b.path("src/g0-core/core.zig"),
        .target = target,
        .optimize = optimize,
    });
    const vendor = "src/g0-http/vendor";
    const protocol = b.createModule(.{
        .root_source_file = b.path(b.fmt("{s}/protocol.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
    });
    const middleware = b.createModule(.{
        .root_source_file = b.path(b.fmt("{s}/middleware/root.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "protocol", .module = protocol }},
    });
    const http_serve = b.createModule(.{
        .root_source_file = b.path(b.fmt("{s}/serve.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "httpx", .module = httpx },
            .{ .name = "protocol", .module = protocol },
            .{ .name = "middleware", .module = middleware },
        },
    });
    http_serve.linkSystemLibrary("zstd", .{});
    const http_router = b.createModule(.{
        .root_source_file = b.path(b.fmt("{s}/router.zig", .{vendor})),
        .target = target,
        .optimize = optimize,
    });
    const foundation_sqlite = b.createModule(.{
        .root_source_file = b.path("src/g0-db/sqlite_connection.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
    });
    foundation_sqlite.linkSystemLibrary("sqlite3", .{});
    const db = b.createModule(.{
        .root_source_file = b.path("src/g0-db/root.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "foundation_sqlite", .module = foundation_sqlite },
        },
    });
    db.linkSystemLibrary("sqlite3", .{});
    const build_options = b.addOptions();
    build_options.addOption([]const u8, "engine", @tagName(engine));
    db.addOptions("build_options", build_options);
    const db_runtime = b.createModule(.{
        .root_source_file = b.path("src/g0-db/runtime.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const migration = b.createModule(.{
        .root_source_file = b.path("src/g0-db/migration.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const config = b.createModule(.{
        .root_source_file = b.path("src/g0-core/config.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "db", .module = db },
        },
    });
    const helper = b.createModule(.{
        .root_source_file = b.path("src/g0-core/helper/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const db_row_values = b.createModule(.{
        .root_source_file = b.path("src/g0-db/row_values.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "db", .module = db }},
    });
    const route = b.createModule(.{
        .root_source_file = b.path("src/g0-core/route.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "db", .module = db },
            .{ .name = "http_router", .module = http_router },
        },
    });
    const dto = b.createModule(.{
        .root_source_file = b.path("src/g0-core/dto.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "core", .module = core }},
    });
    const http_pipeline = b.createModule(.{
        .root_source_file = b.path("src/g0-http/root.zig"),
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

    // ── g1-bootstrap：进程启动配置 ────────────────────────────────────────
    // ── g0-gateway：网关引擎（内嵌到单进程，纯引擎不依赖数据库/路由）─────
    const gateway_core = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/core/root.zig"),
        .target = target,
        .optimize = optimize,
    });
    const gateway_cache = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/cache/root.zig"),
        .target = target,
        .optimize = optimize,
    });
    const gateway_security = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/security/root.zig"),
        .target = target,
        .optimize = optimize,
    });
    const gateway_proxy = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/proxy/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "gateway_core", .module = gateway_core }},
    });
    const gateway_metering = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/metering/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "gateway_core", .module = gateway_core }},
    });
    const gateway_pipeline = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/pipeline/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "gateway_core", .module = gateway_core }},
    });
    const gateway_gate = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/gate/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_pipeline", .module = gateway_pipeline },
            .{ .name = "gateway_metering", .module = gateway_metering },
        },
    });
    const gateway_dispatch = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/dispatch/root.zig"),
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
        .root_source_file = b.path("src/g0-gateway/protocol-bridge/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_pipeline", .module = gateway_pipeline },
        },
    });
    const gateway_forward = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/forward/root.zig"),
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
    const gateway_assembly = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/assembly/root.zig"),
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
    const harness_context = b.createModule(.{
        .root_source_file = b.path("src/g1-harness-context/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "core", .module = core }},
    });

    // ── g1-model-request：模型请求实现 ───────────────────────────────────
    const model_request = b.createModule(.{
        .root_source_file = b.path("src/g1-model-request/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "harness_context", .module = harness_context },
            .{ .name = "gateway_assembly", .module = gateway_assembly },
        },
    });

    // ── g2-model：模型管理面 ─────────────────────────────────────────────
    const model_migrations = b.createModule(.{
        .root_source_file = b.path("src/g2-model/migrations.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "migration", .module = migration }},
    });
    const model_catalog_wire = b.createModule(.{
        .root_source_file = b.path("src/g0-gateway/catalog_wire.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "gateway_core", .module = gateway_core }},
    });
    const model = b.createModule(.{
        .root_source_file = b.path("src/g2-model/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "db", .module = db },
            .{ .name = "db_runtime", .module = db_runtime },
            .{ .name = "migration", .module = migration },
            .{ .name = "migrations", .module = model_migrations },
            .{ .name = "config", .module = config },
            .{ .name = "helper", .module = helper },
            .{ .name = "db_row_values", .module = db_row_values },
            .{ .name = "route", .module = route },
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "catalog_wire", .module = model_catalog_wire },
            .{ .name = "core_dto", .module = dto },
        },
    });

    // ── g2-presets：模型预设 ─────────────────────────────────────────────
    const presets_migrations = b.createModule(.{
        .root_source_file = b.path("src/g2-presets/migrations.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "migration", .module = migration }},
    });
    const presets = b.createModule(.{
        .root_source_file = b.path("src/g2-presets/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "db", .module = db },
            .{ .name = "db_runtime", .module = db_runtime },
            .{ .name = "migration", .module = migration },
            .{ .name = "migrations", .module = presets_migrations },
            .{ .name = "route", .module = route },
        },
    });

    // ── g2-harness-*：平铺的 Harness 模块（共享根构建）───────────────────
    const harness_tools = b.createModule(.{
        .root_source_file = b.path("src/g1-harness-tools/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "core", .module = core }},
    });
    const grep = if (supportsGrep(target.result)) buildGrepIntegration(b, b.path("src/g1-harness-tools"), target, optimize) else null;
    if (grep) |g| linkGrepIntegration(harness_tools, target.result, g.archive);
    const harness_deps: []const *std.Build.Step = if (grep) |g| &.{g.step} else &.{};
    const harness_migrations = b.createModule(.{
        .root_source_file = b.path("src/g1-harness-storage/migrations.zig"),
        .target = target,
        .optimize = optimize,
    });
    const harness_storage = b.createModule(.{
        .root_source_file = b.path("src/g1-harness-storage/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "harness_migrations", .module = harness_migrations },
            .{ .name = "foundation_sqlite", .module = foundation_sqlite },
        },
    });
    harness_storage.linkSystemLibrary("sqlite3", .{});
    harness_storage.linkSystemLibrary("zstd", .{});
    const harness_runtime = b.createModule(.{
        .root_source_file = b.path("src/g2-harness-runtime/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "core", .module = core },
            .{ .name = "harness_context", .module = harness_context },
            .{ .name = "harness_storage", .module = harness_storage },
            .{ .name = "harness_tools", .module = harness_tools },
        },
    });
    const harness_http = b.createModule(.{
        .root_source_file = b.path("src/g3-router/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness_runtime", .module = harness_runtime },
            .{ .name = "route", .module = route },
        },
    });

    // ── g3-config / g3-migration：配置聚合与迁移编排 ─────────────────────
    const g3_config = b.createModule(.{
        .root_source_file = b.path("src/g3-config/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "config", .module = config }},
    });
    const g3_migration = b.createModule(.{
        .root_source_file = b.path("src/g3-migration/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "db", .module = db },
            .{ .name = "db_runtime", .module = db_runtime },
            .{ .name = "model", .module = model },
            .{ .name = "presets", .module = presets },
        },
    });

    // ── 产品装配与测试接线 ───────────────────────────────────────────────
    const schema = g3_migration;
    const test_bootstrap = b.createModule(.{
        .root_source_file = b.path("tests/bootstrap.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "db_runtime", .module = db_runtime },
            .{ .name = "server_schema", .module = schema },
        },
    });
    model.addImport("test_bootstrap", test_bootstrap);
    presets.addImport("test_bootstrap", test_bootstrap);

    const mobile_app = b.createModule(.{
        .root_source_file = b.path("apps/mobile/src/main.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "config", .module = config },
            .{ .name = "process_config", .module = g3_config },
            .{ .name = "db", .module = db },
            .{ .name = "db_runtime", .module = db_runtime },
            .{ .name = "route", .module = route },
            .{ .name = "http", .module = http_pipeline },
            .{ .name = "http_serve", .module = http_serve },
            .{ .name = "model", .module = model },
            .{ .name = "model_request", .module = model_request },
            .{ .name = "g3_config", .module = g3_config },
            .{ .name = "g3_migration", .module = g3_migration },
            .{ .name = "presets", .module = presets },
            .{ .name = "server_schema", .module = schema },
            .{ .name = "harness", .module = harness_http },
            .{ .name = "harness_tools", .module = harness_tools },
            .{ .name = "harness_runtime", .module = harness_runtime },
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_assembly", .module = gateway_assembly },
            .{ .name = "catalog_wire", .module = model_catalog_wire },
            .{ .name = "gateway_gate", .module = gateway_gate },
        },
    });
    mobile_app.linkSystemLibrary("zstd", .{});

    const harness_benchmark_module = b.createModule(.{
        .root_source_file = b.path("src/g1-harness-tools/benchmark/main.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{.{ .name = "harness_tools", .module = harness_tools }},
    });
    harness_benchmark_module.linkSystemLibrary("sqlite3", .{});
    harness_benchmark_module.linkSystemLibrary("zstd", .{});
    const harness_benchmark = b.addExecutable(.{ .name = "mi-harness-benchmark", .root_module = harness_benchmark_module });
    for (harness_deps) |dep| harness_benchmark.step.dependOn(dep);
    const install_harness_benchmark = b.addInstallArtifact(harness_benchmark, .{});
    const run_harness_benchmark = b.addRunArtifact(harness_benchmark);
    run_harness_benchmark.addPassthruArgs();
    const benchmark_step = b.step("benchmark", "Run native Harness tool benchmarks");
    benchmark_step.dependOn(&install_harness_benchmark.step);
    benchmark_step.dependOn(&run_harness_benchmark.step);

    const mobile = b.addExecutable(.{ .name = "kymido-mobile", .root_module = mobile_app });
    for (harness_deps) |dep| mobile.step.dependOn(dep);
    if (product == .mobile or product == .all) b.installArtifact(mobile);
    const run_dev = b.addRunArtifact(mobile);
    run_dev.addPassthruArgs();
    b.step("run-dev", "Run the single-process mobile backend").dependOn(&run_dev.step);

    const test_all = b.step("test", "Run module and product integration tests");
    const test_api = b.step("test-api", "Test model and presets");
    const test_db = b.step("test-db", "Test core database and schema ownership");
    const test_core = b.step("test-core", "Test shared contracts and HTTP adapter");
    const test_harness = b.step("test-harness", "Test embedded Harness runtime and HTTP boundary");
    const test_contract = b.step("test-contract", "Test request isolation and Gateway wire contract");
    for ([_]*std.Build.Step{ test_api, test_db, test_core, test_harness, test_contract }) |step| test_all.dependOn(step);

    for ([_]*std.Build.Module{ model, presets }) |module| addTests(b, module, test_api, filters);
    for ([_]*std.Build.Module{ db, db_runtime, migration, foundation_sqlite }) |module| addTests(b, module, test_db, filters);
    for ([_]*std.Build.Module{ core, dto, config, helper, route, http_router, http_serve, http_pipeline }) |module| addTests(b, module, test_core, filters);
    for ([_]*std.Build.Module{ harness_http, harness_context, harness_storage, harness_runtime, model_request, g3_config, g3_migration }) |module| addTestsWithDeps(b, module, test_harness, filters, harness_deps);
    addTestsWithDeps(b, harness_tools, test_harness, filters, harness_deps);
    for ([_]*std.Build.Module{ gateway_core, gateway_dispatch, gateway_assembly, gateway_forward, gateway_gate, gateway_pipeline, gateway_metering, gateway_cache, gateway_security, gateway_proxy, gateway_protocol_bridge }) |module| addTests(b, module, test_contract, filters);

    const ownership_tests = b.createModule(.{
        .root_source_file = b.path("tests/schema_ownership.zig"),
        .target = target,
        .imports = &.{
            .{ .name = "db", .module = db },
            .{ .name = "db_runtime", .module = db_runtime },
            .{ .name = "server_schema", .module = schema },
            .{ .name = "migration", .module = migration },
        },
    });
    addTests(b, ownership_tests, test_db, filters);
    const access_tests = b.createModule(.{
        .root_source_file = b.path("tests/http_access.zig"),
        .target = target,
        .imports = &.{ .{ .name = "harness", .module = harness_http }, .{ .name = "route", .module = route } },
    });
    addTestsWithDeps(b, access_tests, test_harness, filters, harness_deps);
    const host_tests = b.createModule(.{
        .root_source_file = b.path("tests/host_runtime.zig"),
        .target = target,
        .link_libc = true,
        .imports = &.{ .{ .name = "harness_runtime", .module = harness_runtime }, .{ .name = "harness_context", .module = harness_context }, .{ .name = "harness_storage", .module = harness_storage }, .{ .name = "harness_tools", .module = harness_tools }, .{ .name = "core", .module = core }, .{ .name = "model", .module = model }, .{ .name = "model_request", .module = model_request } },
    });
    host_tests.linkSystemLibrary("sqlite3", .{});
    host_tests.linkSystemLibrary("zstd", .{});
    addTestsWithDeps(b, host_tests, test_harness, filters, harness_deps);
    const tool_tests = b.createModule(.{
        .root_source_file = b.path("tests/tool_read_write.zig"),
        .target = target,
        .link_libc = true,
        .imports = &.{ .{ .name = "harness_runtime", .module = harness_runtime }, .{ .name = "harness_context", .module = harness_context }, .{ .name = "harness_storage", .module = harness_storage }, .{ .name = "harness_tools", .module = harness_tools }, .{ .name = "core", .module = core }, .{ .name = "model", .module = model }, .{ .name = "model_request", .module = model_request } },
    });
    tool_tests.linkSystemLibrary("sqlite3", .{});
    tool_tests.linkSystemLibrary("zstd", .{});
    addTestsWithDeps(b, tool_tests, test_harness, filters, harness_deps);
    // 连真实端点的集成测试：独立步骤，需 KYMIDO_LIVE=1；不并入默认 test。
    const live_tests = b.createModule(.{
        .root_source_file = b.path("tests/live.zig"),
        .target = target,
        .link_libc = true,
        .imports = &.{ .{ .name = "harness_runtime", .module = harness_runtime }, .{ .name = "harness_context", .module = harness_context }, .{ .name = "harness_storage", .module = harness_storage }, .{ .name = "harness_tools", .module = harness_tools }, .{ .name = "core", .module = core }, .{ .name = "model", .module = model }, .{ .name = "model_request", .module = model_request } },
    });
    live_tests.linkSystemLibrary("sqlite3", .{});
    live_tests.linkSystemLibrary("zstd", .{});
    const test_live = b.step("test-live", "Run live endpoint integration tests (requires KYMIDO_LIVE=1)");
    addTestsWithDeps(b, live_tests, test_live, filters, harness_deps);
    // 单进程 apps 测试：http_main 分流、gateway_catalog/fromWire、UsageSink、gateway_runtime 重载与本地闸门。
    addTestsWithDeps(b, mobile_app, test_harness, filters, harness_deps);
}

fn addTests(b: *std.Build, module: *std.Build.Module, step: *std.Build.Step, filters: []const []const u8) void {
    addTestsWithDeps(b, module, step, filters, &.{});
}

fn addTestsWithDeps(b: *std.Build, module: *std.Build.Module, step: *std.Build.Step, filters: []const []const u8, deps: []const *std.Build.Step) void {
    const tests = b.addTest(.{ .root_module = module, .filters = filters });
    for (deps) |dep| tests.step.dependOn(dep);
    step.dependOn(&b.addRunArtifact(tests).step);
}
