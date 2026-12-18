//! harness 业务的配置项：内嵌 Host 是否启用、所有者与工作目录；
//! 私有库目录来自进程级 `config.paths.data_dir`（见 apps/mobile）。
const std = @import("std");

/// 与 packages/core/src/config.zig 的 Spec 同形；harness 不导入 Foundation 的
/// config 模块（它有自己的 ZON 配置层），因此本地声明结构并由产品转换。
pub const Spec = struct {
    key: []const u8,
    env: []const u8,
    fallback: []const u8,
};

pub const harness_config: []const Spec = &.{
    .{ .key = "config.harness.enabled", .env = "KYMIDO_HARNESS_ENABLED", .fallback = "false" },
    .{ .key = "config.harness.gateway_url", .env = "KYMIDO_GATEWAY_URL", .fallback = "http://127.0.0.1:3002/v1" },
    .{ .key = "config.harness.owner_key", .env = "KYMIDO_HARNESS_OWNER_KEY", .fallback = "" },
    .{ .key = "config.harness.cwd", .env = "KYMIDO_HARNESS_CWD", .fallback = "" },
    .{ .key = "config.harness.preset", .env = "KYMIDO_HARNESS_PRESET", .fallback = "" },
    .{ .key = "config.harness.max_concurrent_sessions", .env = "KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS", .fallback = "128" },
};
