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
