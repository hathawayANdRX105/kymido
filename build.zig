const std = @import("std");
const Core = @import("pkg/g0-core/build.zig");
const Gateway = @import("pkg/g1-gateway/build.zig");
const Reply = @import("pkg/g2-reply/build.zig");
const Presets = @import("pkg/g2-presets/build.zig");
const Harness = @import("pkg/g2-harness/build.zig");
const Bootstrap = @import("pkg/g1-bootstrap/build.zig");

const Product = enum { mobile, all };

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const engine = b.option(Core.Engine, "engine", "Storage engine") orelse .sqlite;
    const product = b.option(Product, "app", "Product to install") orelse .all;
    const filter = b.option([]const u8, "test-filter", "Only run matching tests");
    var filter_buf: [1][]const u8 = undefined;
    const filters: []const []const u8 = if (filter) |text| blk: {
        filter_buf[0] = text;
        break :blk &filter_buf;
    } else &.{};

    // HTTP 传输与路由：mi-http 源码镜像在 g0-core/src/http/vendor/，
    // 由 core 的 createHttp 建模块；这里只提供 httpx 协议引擎。
    const httpx_dep = b.dependency("httpx", .{ .target = target, .optimize = optimize });
    const http_modules = Core.createHttp(b, b.path("pkg/g0-core"), target, optimize, httpx_dep.module("httpx"));
    const f = Core.create(b, b.path("pkg/g0-core"), target, optimize, engine, http_modules.http_serve, http_modules.http_router, null);
    // 本机（Android 沙箱）没有静态 libc：http_serve 的测试链接一个系统库，
    // 让它走动态链接路径。
    f.http_serve.linkSystemLibrary("zstd", .{});
    // 网关是纯引擎（g1 层）：只依赖 g0 的 http_serve。
    const gateway_modules = Gateway.createGateway(b, b.path("pkg/g1-gateway"), target, optimize, f.http_serve);
    const gateway_core = gateway_modules.core;
    const gateway_wire = b.createModule(.{
        .root_source_file = b.path("pkg/g2-reply/src/gateway_wire/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "gateway_core", .module = gateway_core },
            .{ .name = "gateway_control_wire", .module = gateway_modules.control_wire },
        },
    });
    // reply：模型请求域的管理面（渠道/别名/探针 + 网关控制面）。
    const reply = Reply.create(b, b.path("pkg/g2-reply"), target, optimize, f, f.dto, gateway_core, gateway_modules.control_wire, gateway_modules.assembly, gateway_modules.host, gateway_modules.gate, f.http_serve);
    const presets = Presets.create(b, b.path("pkg/g2-presets"), target, optimize, f, f.dto);
    const harness_modules = Harness.create(b, b.path("pkg/g2-harness"), target, optimize, f.foundation_sqlite, f.dto, f.route);
    const native = harness_modules.native;
    const harness = harness_modules.adapter;
    const extension = harness_modules.extension;
    const bootstrap_modules = Bootstrap.create(b, b.path("pkg/g1-bootstrap"), target, optimize, f);
    const schema = b.createModule(.{
        .root_source_file = b.path("apps/mobile/src/schema.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "reply", .module = reply },
            .{ .name = "presets", .module = presets },
            .{ .name = "db", .module = f.db },
            .{ .name = "db_runtime", .module = f.db_runtime },
            .{ .name = "migration", .module = f.migration },
        },
    });
    const bootstrap = b.createModule(.{
        .root_source_file = b.path("tests/bootstrap.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "db_runtime", .module = f.db_runtime },
            .{ .name = "server_schema", .module = schema },
        },
    });
    for ([_]*std.Build.Module{ reply, presets }) |module| module.addImport("test_bootstrap", bootstrap);

    // 移动端产品：一个可执行文件多种角色（multicall）：
    //   serve（启动器）/ http（管理面）/ harness（Harness HTTP）/ gateway（数据面）。
    const mobile_app = b.createModule(.{
        .root_source_file = b.path("apps/mobile/src/main.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "config", .module = f.config },
            .{ .name = "process_config", .module = bootstrap_modules },
            .{ .name = "db", .module = f.db },
            .{ .name = "db_runtime", .module = f.db_runtime },
            .{ .name = "route", .module = f.route },
            .{ .name = "http", .module = f.http_pipeline },
            .{ .name = "http_serve", .module = f.http_serve },
            .{ .name = "reply", .module = reply },
            .{ .name = "presets", .module = presets },
            .{ .name = "server_schema", .module = schema },
            .{ .name = "harness", .module = harness },
            .{ .name = "harness_native", .module = native },
            .{ .name = "harness_extension", .module = extension },
            .{ .name = "gateway_host", .module = gateway_modules.host },
        },
    });
    mobile_app.linkSystemLibrary("zstd", .{});

    // ripgrep 静态库由 harness 工厂产出的 cargo step 构建，先于任何链接。
    const harness_deps: []const *std.Build.Step = if (harness_modules.grep) |grep| &.{grep.step} else &.{};
    const harness_benchmark_module = b.createModule(.{
        .root_source_file = b.path("pkg/g2-harness/benchmark/main.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = native }},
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
    b.step("run-dev", "Run the mobile launcher (http + harness + gateway)").dependOn(&run_dev.step);

    const test_all = b.step("test", "Run package and product integration tests");
    const test_api = b.step("test-api", "Test Reply and Presets");
    const test_db = b.step("test-db", "Test core database and schema ownership");
    const test_core = b.step("test-core", "Test shared contracts and HTTP adapter");
    const test_harness = b.step("test-harness", "Test embedded Harness Host and HTTP boundary");
    const test_contract = b.step("test-contract", "Test request isolation and Gateway wire contract");
    for ([_]*std.Build.Step{ test_api, test_db, test_core, test_harness, test_contract }) |step| test_all.dependOn(step);

    for ([_]*std.Build.Module{ reply, presets }) |module| addTests(b, module, test_api, filters);
    for ([_]*std.Build.Module{ f.db, f.db_runtime, f.migration, f.foundation_sqlite }) |module| addTests(b, module, test_db, filters);
    for ([_]*std.Build.Module{ f.core, f.dto, f.config, f.helper, f.route, f.http_serve, f.http_pipeline }) |module| addTests(b, module, test_core, filters);
    for ([_]*std.Build.Module{ native, harness, extension }) |module| addTestsWithDeps(b, module, test_harness, filters, harness_deps);
    addTests(b, gateway_wire, test_contract, filters);
    // 数据面模块自带的测试（选择器、分层规则、调度器）只在 vendor 时被编译，
    // 因此单独挂到 test-contract：改数据面必须有可执行的门。
    for ([_]*std.Build.Module{ gateway_modules.core, gateway_modules.dispatch, gateway_modules.assembly }) |module| addTests(b, module, test_contract, filters);

    const ownership_tests = b.createModule(.{
        .root_source_file = b.path("tests/schema_ownership.zig"),
        .target = target,
        .imports = &.{
            .{ .name = "db", .module = f.db },              .{ .name = "db_runtime", .module = f.db_runtime },
            .{ .name = "server_schema", .module = schema }, .{ .name = "migration", .module = f.migration },
        },
    });
    addTests(b, ownership_tests, test_db, filters);
    const catalog_tests = b.createModule(.{
        .root_source_file = b.path("tests/catalog_wire_contract.zig"),
        .target = target,
        .imports = &.{.{ .name = "gateway_wire", .module = gateway_wire }},
    });
    addTests(b, catalog_tests, test_contract, filters);
    const access_tests = b.createModule(.{
        .root_source_file = b.path("pkg/g2-harness/tests/http_access.zig"),
        .target = target,
        .imports = &.{ .{ .name = "harness_extension", .module = extension }, .{ .name = "route", .module = f.route } },
    });
    addTestsWithDeps(b, access_tests, test_harness, filters, harness_deps);
    const host_tests = b.createModule(.{
        .root_source_file = b.path("pkg/g2-harness/tests/host_runtime.zig"),
        .target = target,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = native }},
    });
    host_tests.linkSystemLibrary("sqlite3", .{});
    host_tests.linkSystemLibrary("zstd", .{});
    addTestsWithDeps(b, host_tests, test_harness, filters, harness_deps);
    const tool_tests = b.createModule(.{
        .root_source_file = b.path("pkg/g2-harness/tests/tool_read_write.zig"),
        .target = target,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = native }},
    });
    tool_tests.linkSystemLibrary("sqlite3", .{});
    tool_tests.linkSystemLibrary("zstd", .{});
    addTestsWithDeps(b, tool_tests, test_harness, filters, harness_deps);
}

fn addTests(b: *std.Build, module: *std.Build.Module, step: *std.Build.Step, filters: []const []const u8) void {
    addTestsWithDeps(b, module, step, filters, &.{});
}

/// 链接产物依赖外部构建步骤时（如 harness 的 ripgrep 静态库），在这里声明。
fn addTestsWithDeps(b: *std.Build, module: *std.Build.Module, step: *std.Build.Step, filters: []const []const u8, deps: []const *std.Build.Step) void {
    const tests = b.addTest(.{ .root_module = module, .filters = filters });
    for (deps) |dep| tests.step.dependOn(dep);
    step.dependOn(&b.addRunArtifact(tests).step);
}
