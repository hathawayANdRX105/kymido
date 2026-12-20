//! 进程级配置聚合（g3）：监听、数据目录、认证、Harness 与 gateway 运行参数。
const config = @import("config");
pub const process_config = @import("process_config.zig").process_config;
pub const gateway_env = @import("gateway.zig").gateway_env;
pub const GatewayConfig = @import("gateway.zig").Config;
pub const Config = GatewayConfig;
pub const auth_spec = [_]config.Spec{
    .{ .key = "config.auth.jwt_secret", .env = "KYMIDO_JWT_SECRET", .fallback = "" },
};
pub const harness_spec = [_]config.Spec{
    .{ .key = "config.harness.enabled", .env = "KYMIDO_HARNESS_ENABLED", .fallback = "false" },
    .{ .key = "config.harness.owner_key", .env = "KYMIDO_HARNESS_OWNER_KEY", .fallback = "" },
    .{ .key = "config.harness.cwd", .env = "KYMIDO_HARNESS_CWD", .fallback = "" },
    .{ .key = "config.harness.preset", .env = "KYMIDO_HARNESS_PRESET", .fallback = "" },
    .{ .key = "config.harness.max_concurrent_sessions", .env = "KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS", .fallback = "128" },
};
pub const sets = [_]config.Set{ process_config, &auth_spec, &harness_spec };

pub fn load(allocator: std.mem.Allocator, environ: std.process.Environ, args: []const []const u8) config.Config {
    return config.loadAllGroups(allocator, environ, args, &sets);
}
const std = @import("std");

test "load 聚合进程、认证、Harness 配置并应用环境变量覆盖" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var env = std.process.Environ.Map.init(a);
    defer env.deinit();
    try env.put("KYMIDO_LISTEN", "0.0.0.0:9999");
    // 空值视为未设置，回落到 fallback。
    try env.put("KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS", "");
    try env.put("KYMIDO_HARNESS_OWNER_KEY", "owner-1");
    const block = try env.createPosixBlock(a, .{});
    defer block.deinit(a);
    const environ: std.process.Environ = .{ .block = block };

    var cfg = load(a, environ, &.{ "kymido", "serve" });
    defer cfg.deinit(a);
    try std.testing.expectEqualStrings("0.0.0.0:9999", cfg.value("config.server.listen").?);
    try std.testing.expectEqual(config.Source.env, cfg.source("config.server.listen").?);
    try std.testing.expectEqualStrings("owner-1", cfg.value("config.harness.owner_key").?);
    // 空环境变量回落默认值。
    try std.testing.expectEqualStrings("128", cfg.value("config.harness.max_concurrent_sessions").?);
    try std.testing.expectEqualStrings("false", cfg.value("config.harness.enabled").?);
    try std.testing.expectEqualStrings("", cfg.value("config.auth.jwt_secret").?);
    try std.testing.expectEqualStrings(".kymido", cfg.value("config.paths.data_dir").?);
    try std.testing.expectEqual(config.Source.fallback, cfg.source("config.paths.data_dir").?);
}
