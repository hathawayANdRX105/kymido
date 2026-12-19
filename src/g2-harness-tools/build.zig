const std = @import("std");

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

pub const Modules = struct {
    module: *std.Build.Module,
    grep: ?IntegrationGrep,
};

pub fn create(
    b: *std.Build,
    source: std.Build.LazyPath,
    target: std.Build.ResolvedTarget,
    optimize: std.builtin.OptimizeMode,
    harness_types: *std.Build.Module,
) Modules {
    const module = b.createModule(.{
        .root_source_file = source.path(b, "src/root.zig"),
        .target = target,
        .optimize = optimize,
        .imports = &.{.{ .name = "harness_types", .module = harness_types }},
    });
    const grep = if (supportsGrep(target.result)) buildGrepIntegration(b, source, target, optimize) else null;
    if (grep) |g| linkGrepIntegration(module, target.result, g.archive);
    return .{ .module = module, .grep = grep };
}

pub fn build(b: *std.Build) void {
    const target = b.standardTargetOptions(.{});
    const optimize = b.standardOptimizeOption(.{});
    const types = b.dependency("harness_types", .{ .target = target, .optimize = optimize });
    const modules = create(b, b.path("."), target, optimize, types.module("harness_types"));
    b.modules.put(b.graph.arena, "harness_tools", modules.module) catch @panic("OOM");
    const tests = b.addTest(.{ .root_module = modules.module });
    if (modules.grep) |grep| tests.step.dependOn(grep.step);
    b.step("test", "Test harness tools").dependOn(&b.addRunArtifact(tests).step);
    const grep_step = b.step("grep", "Build the embedded ripgrep static library");
    if (modules.grep) |grep| grep_step.dependOn(grep.step);
}
