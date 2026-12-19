const std = @import("std");
const Core = @import("src/g0-core/build.zig");
const Gateway = @import("src/g1-gateway/build.zig");
const Reply = @import("src/g2-model-reply/build.zig");
const Presets = @import("src/g2-presets/build.zig");
const Harness = @import("src/g2-harness/build.zig");
const HarnessTypes = @import("src/g2-harness-types/build.zig");
const HarnessConfig = @import("src/g2-harness-config/build.zig");
const HarnessContext = @import("src/g2-harness-context/build.zig");
const HarnessTools = @import("src/g2-harness-tools/build.zig");
const HarnessAssembly = @import("src/g2-harness-assembly/build.zig");
const HarnessStorage = @import("src/g2-harness-storage/build.zig");
const HarnessModel = @import("src/g2-harness-model/build.zig");
const HarnessRuntime = @import("src/g2-harness-runtime/build.zig");
const HarnessHttp = @import("src/g2-harness-http/build.zig");
const Bootstrap = @import("src/g1-bootstrap/build.zig");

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

    const httpx_dep = b.dependency("httpx", .{ .target = target, .optimize = optimize });
    const http_modules = Core.createHttp(b, b.path("src/g0-core"), target, optimize, httpx_dep.module("httpx"));
    const f = Core.create(b, b.path("src/g0-core"), target, optimize, engine, http_modules.http_serve, http_modules.http_router, null);
    f.http_serve.linkSystemLibrary("zstd", .{});
    const gateway_modules = Gateway.createGateway(b, b.path("src/g1-gateway"), target, optimize, f.http_serve);
    const gateway_core = gateway_modules.core;
    const reply = Reply.create(b, b.path("src/g2-model-reply"), target, optimize, f, f.dto, gateway_core, gateway_modules.catalog_wire);
    const presets = Presets.create(b, b.path("src/g2-presets"), target, optimize, f, f.dto);

    // Harness 拆分为平铺包：types → tools/config/context/storage → model/runtime → entry → http。
    const harness_types = HarnessTypes.create(b, b.path("src/g2-harness-types"), target, optimize);
    const harness_config = HarnessConfig.create(b, b.path("src/g2-harness-config"), target, optimize);
    const harness_context = HarnessContext.create(b, b.path("src/g2-harness-context"), target, optimize, harness_types);
    const harness_tools_modules = HarnessTools.create(b, b.path("src/g2-harness-tools"), target, optimize, harness_types);
    const harness_tools = harness_tools_modules.module;
    const harness_assembly = HarnessAssembly.create(b, b.path("src/g2-harness-assembly"), target, optimize, harness_types, harness_tools);
    const harness_storage = HarnessStorage.create(b, b.path("src/g2-harness-storage"), target, optimize, harness_types, f.foundation_sqlite);
    const harness_model = HarnessModel.create(b, b.path("src/g2-harness-model"), target, optimize, harness_types, harness_context, gateway_modules.assembly);
    const harness_runtime = HarnessRuntime.create(b, b.path("src/g2-harness-runtime"), target, optimize, harness_types, harness_context, harness_storage);
    const native = Harness.create(b, b.path("src/g2-harness"), target, optimize, harness_types, harness_model, harness_runtime, harness_context, harness_storage, harness_tools, harness_assembly, harness_config);
    const http_modules_harness = HarnessHttp.create(b, b.path("src/g2-harness-http"), target, optimize, native, f.dto, f.route);
    const adapter = http_modules_harness.adapter;
    const extension = http_modules_harness.extension;
    const bootstrap_modules = Bootstrap.create(b, b.path("src/g1-bootstrap"), target, optimize, f);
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
            .{ .name = "harness", .module = adapter },
            .{ .name = "harness_native", .module = native },
            .{ .name = "harness_extension", .module = extension },
            .{ .name = "gateway_host", .module = gateway_modules.host },
        },
    });
    mobile_app.linkSystemLibrary("zstd", .{});

    const harness_deps: []const *std.Build.Step = if (harness_tools_modules.grep) |grep| &.{grep.step} else &.{};
    const harness_benchmark_module = b.createModule(.{
        .root_source_file = b.path("src/g2-harness/benchmark/main.zig"),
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
    for ([_]*std.Build.Module{ native, adapter, extension, harness_types, harness_config, harness_context, harness_storage, harness_model, harness_runtime, harness_assembly }) |module| addTestsWithDeps(b, module, test_harness, filters, harness_deps);
    addTestsWithDeps(b, harness_tools, test_harness, filters, harness_deps);
    addTests(b, gateway_modules.catalog_wire, test_contract, filters);
    for ([_]*std.Build.Module{ gateway_modules.core, gateway_modules.dispatch, gateway_modules.assembly, gateway_modules.forward }) |module| addTests(b, module, test_contract, filters);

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
        .imports = &.{.{ .name = "gateway_catalog_wire", .module = gateway_modules.catalog_wire }},
    });
    addTests(b, catalog_tests, test_contract, filters);
    const access_tests = b.createModule(.{
        .root_source_file = b.path("src/g2-harness/tests/http_access.zig"),
        .target = target,
        .imports = &.{ .{ .name = "harness_extension", .module = extension }, .{ .name = "route", .module = f.route } },
    });
    addTestsWithDeps(b, access_tests, test_harness, filters, harness_deps);
    const host_tests = b.createModule(.{
        .root_source_file = b.path("src/g2-harness/tests/host_runtime.zig"),
        .target = target,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = native }},
    });
    host_tests.linkSystemLibrary("sqlite3", .{});
    host_tests.linkSystemLibrary("zstd", .{});
    addTestsWithDeps(b, host_tests, test_harness, filters, harness_deps);
    const tool_tests = b.createModule(.{
        .root_source_file = b.path("src/g2-harness/tests/tool_read_write.zig"),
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

fn addTestsWithDeps(b: *std.Build, module: *std.Build.Module, step: *std.Build.Step, filters: []const []const u8, deps: []const *std.Build.Step) void {
    const tests = b.addTest(.{ .root_module = module, .filters = filters });
    for (deps) |dep| tests.step.dependOn(dep);
    step.dependOn(&b.addRunArtifact(tests).step);
}
