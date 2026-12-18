const std = @import("std");

pub const Modules = struct {
    native: *std.Build.Module,
    adapter: *std.Build.Module,
    extension: *std.Build.Module,
    /// ripgrep 静态库：调用方在自己的 step 上依赖它，保证先 cargo build。
    grep: ?IntegrationGrep,
};

/// ripgrep 集成产物：`cargo build` 的归档路径与构建 step。
pub const IntegrationGrep = struct {
    archive: std.Build.LazyPath,
    step: *std.Build.Step,
};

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

fn supportsGrep(target: std.Target) bool {
    return switch (target.os.tag) {
        .linux => !target.abi.isAndroid(),
        .macos, .windows => true,
        else => false,
    };
}

fn rustArchiveName(target: std.Target) []const u8 {
    return if (target.os.tag == .windows and target.abi == .msvc)
        "mi_harness_grep_ffi.lib"
    else
        "libmi_harness_grep_ffi.a";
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

fn createMigrations(b: *std.Build, source: std.Build.LazyPath, target: std.Build.ResolvedTarget, optimize: std.builtin.OptimizeMode) *std.Build.Module {
    return b.createModule(.{
        .root_source_file = source.path(b, "src/migrations.zig"),
        .target = target,
        .optimize = optimize,
    });
}

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    foundation_sqlite: *std.Build.Module,
    dto: *std.Build.Module,
    route: *std.Build.Module,
) Modules {
    const migrations = createMigrations(b, source, target, optimize);
    const native = b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{
            .{ .name = "foundation_sqlite", .module = foundation_sqlite },
            .{ .name = "harness_migrations", .module = migrations },
        },
    });
    native.linkSystemLibrary("sqlite3", .{});
    native.linkSystemLibrary("zstd", .{});
    // 内建 grep 走 ripgrep 的 C-ABI（integration/grep 的 Rust 静态库）。
    const grep_integration = if (supportsGrep(target.result))
        buildGrepIntegration(b, source, target, optimize)
    else
        null;
    if (grep_integration) |grep| linkGrepIntegration(native, target.result, grep.archive);

    const adapter = b.createModule(.{
        .root_source_file = source.path(b, "src/http/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "mi_harness", .module = native },
            .{ .name = "dto", .module = dto },
        },
    });
    const extension = b.createModule(.{
        .root_source_file = source.path(b, "src/http/extension.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "route", .module = route },
            .{ .name = "dto", .module = dto },
            .{ .name = "harness", .module = adapter },
        },
    });
    return .{ .native = native, .adapter = adapter, .extension = extension, .grep = grep_integration };
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const engine = b.option([]const u8, "engine", "Product storage engine") orelse "sqlite";
    const core = b.dependency("foundation", .{ .target = target, .optimize = optimize, .engine = engine });
    const dto_module = core.module("dto");
    const modules = create(
        b,
        b.path("."),
        target,
        optimize,
        core.module("foundation_sqlite"),
        dto_module,
        core.module("route"),
    );
    b.modules.put(b.graph.arena, "mi_harness", modules.native) catch @panic("OOM");
    b.modules.put(b.graph.arena, "harness", modules.adapter) catch @panic("OOM");
    b.modules.put(b.graph.arena, "harness_extension", modules.extension) catch @panic("OOM");

    // 外部调用方（apps/根构建）在自己的 installArtifact 上依赖这个 step，
    // 保证 ripgrep 静态库先由 cargo 产出再去链接。
    const grep_step = b.step("grep", "Build the embedded ripgrep static library");
    if (modules.grep) |grep| grep_step.dependOn(grep.step);

    const executable_module = b.createModule(.{
        .root_source_file = b.path("src/main.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{
            .{ .name = "foundation_sqlite", .module = core.module("foundation_sqlite") },
            .{ .name = "harness_migrations", .module = createMigrations(b, b.path("."), target, optimize) },
        },
    });
    executable_module.linkSystemLibrary("sqlite3", .{});
    executable_module.linkSystemLibrary("zstd", .{});
    if (modules.grep) |grep| linkGrepIntegration(executable_module, target.result, grep.archive);
    const executable = b.addExecutable(.{ .name = "mi-harness", .root_module = executable_module });
    if (modules.grep) |grep| executable.step.dependOn(grep.step);
    b.installArtifact(executable);
    const run = b.addRunArtifact(executable);
    b.step("run", "Run the Harness CLI").dependOn(&run.step);

    const test_step = b.step("test", "Run Harness unit, host and HTTP adapter tests");
    const native_tests = b.addTest(.{ .root_module = modules.native });
    if (modules.grep) |grep| native_tests.step.dependOn(grep.step);
    test_step.dependOn(&b.addRunArtifact(native_tests).step);

    const live_module = b.createModule(.{
        .root_source_file = b.path("tests/live.zig"),
        .target = b.graph.host,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = modules.native }},
    });
    live_module.linkSystemLibrary("sqlite3", .{});
    live_module.linkSystemLibrary("zstd", .{});
    const live_tests = b.addTest(.{ .root_module = live_module });
    if (modules.grep) |grep| live_tests.step.dependOn(grep.step);
    test_step.dependOn(&b.addRunArtifact(live_tests).step);

    const host_module = b.createModule(.{
        .root_source_file = b.path("tests/host_runtime.zig"),
        .target = b.graph.host,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = modules.native }},
    });
    host_module.linkSystemLibrary("sqlite3", .{});
    host_module.linkSystemLibrary("zstd", .{});
    const host_tests = b.addTest(.{ .root_module = host_module });
    if (modules.grep) |grep| host_tests.step.dependOn(grep.step);
    test_step.dependOn(&b.addRunArtifact(host_tests).step);

    const tool_test_module = b.createModule(.{
        .root_source_file = b.path("tests/tool_read_write.zig"),
        .target = b.graph.host,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = modules.native }},
    });
    tool_test_module.linkSystemLibrary("sqlite3", .{});
    tool_test_module.linkSystemLibrary("zstd", .{});
    const tool_tests = b.addTest(.{ .root_module = tool_test_module });
    if (modules.grep) |grep| tool_tests.step.dependOn(grep.step);
    test_step.dependOn(&b.addRunArtifact(tool_tests).step);

    const access_module = b.createModule(.{
        .root_source_file = b.path("tests/http_access.zig"),
        .target = b.graph.host,
        .optimize = optimize,
        .imports = &.{
            .{ .name = "harness_extension", .module = modules.extension },
            .{ .name = "route", .module = core.module("route") },
        },
    });
    const access_tests = b.addTest(.{ .root_module = access_module });
    if (modules.grep) |grep| access_tests.step.dependOn(grep.step);
    test_step.dependOn(&b.addRunArtifact(access_tests).step);

    const test_host = b.step("test-host", "Test the embedded Harness Host API");
    test_host.dependOn(&b.addRunArtifact(host_tests).step);

    const benchmark_module = b.createModule(.{
        .root_source_file = b.path("benchmark/main.zig"),
        .target = target,
        .optimize = optimize,
        .link_libc = true,
        .imports = &.{.{ .name = "mi_harness", .module = modules.native }},
    });
    benchmark_module.linkSystemLibrary("sqlite3", .{});
    benchmark_module.linkSystemLibrary("zstd", .{});
    const benchmark = b.addExecutable(.{ .name = "mi-harness-benchmark", .root_module = benchmark_module });
    if (modules.grep) |grep| benchmark.step.dependOn(grep.step);
    const install_benchmark = b.addInstallArtifact(benchmark, .{});
    const run_benchmark = b.addRunArtifact(benchmark);
    run_benchmark.addPassthruArgs();
    const benchmark_step = b.step("benchmark", "Run native Harness tool benchmarks");
    benchmark_step.dependOn(&install_benchmark.step);
    benchmark_step.dependOn(&run_benchmark.step);
}
