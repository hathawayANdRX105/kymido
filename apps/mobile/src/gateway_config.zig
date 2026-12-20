//! 内嵌 gateway 的运行配置（仅由 apps 读取）。
//!
//! 独立数据面从环境变量而非文件配置：管理面的整体配置规则是
//! `env > database > default`，没有文件渠道（`docs/architecture.md` §5）。
//!
//! 对于含义相同的键，其默认值与原 `gatewayd` 守护进程对齐，
//! 因此从 `gatewayd` 迁移过来的运维人员会看到相同数值。

const std = @import("std");

const Allocator = std.mem.Allocator;

/// 进程环境变量名。配置读取点共用这一组常量，改名只需改这里。
pub const gateway_env = struct {
    pub const max_request_bytes = "GATEWAY_MAX_REQUEST_BYTES";
    pub const selector = "GATEWAY_SELECTOR";
    pub const sticky = "GATEWAY_STICKY";
    pub const digest = "GATEWAY_DIGEST";
    pub const cache_ttl_secs = "GATEWAY_CACHE_TTL_SECS";
    pub const token_tpm = "GATEWAY_TOKEN_TPM";
    pub const ratelimit_max = "GATEWAY_RATELIMIT_MAX";
    pub const ratelimit_window = "GATEWAY_RATELIMIT_WINDOW";
    pub const max_concurrency = "GATEWAY_MAX_CONCURRENCY";
    pub const trusted_proxies = "GATEWAY_TRUSTED_PROXIES";
    pub const retry_attempts = "GATEWAY_RETRY_ATTEMPTS";
    pub const retry_budget_ms = "GATEWAY_RETRY_BUDGET_MS";
    pub const first_byte_ms = "GATEWAY_FIRST_BYTE_MS";
    pub const reload_secs = "GATEWAY_RELOAD_SECS";
};

pub const Config = struct {
    /// 可接受的最大请求体字节数。LLM 提示词可能很大；库会在流水线运行前
    /// 收集请求体，因此这是内存防护。
    max_request_bytes: usize = 32 * 1024 * 1024,

    /// 分发策略（`p2c` | `weighted_random`）。启动时固定。
    selector: []const u8 = "p2c",
    /// 前缀缓存粘性路由。启动时固定。
    sticky_enabled: bool = true,
    /// 窗口化 t-digest 延迟信号。启动时固定。
    digest_enabled: bool = false,
    /// 响应缓存 TTL，单位为秒；`0` 表示禁用缓存。
    response_cache_ttl_secs: u32 = 0,
    /// 全局默认的单渠道 token 预算（TPM）；`0` 表示无预算。
    token_tpm_default: u64 = 0,
    /// 单 token 限流。
    ratelimit_max_requests: u32 = 1_000,
    ratelimit_window_seconds: u32 = 60,
    /// 全局转发并发上限。
    global_max_concurrency: u32 = 64,
    /// 受信代理地址段（逗号分隔 CIDR）。只有来自这些地址的请求才采信
    /// `x-forwarded-for`；空 = 不信任任何代理。
    trusted_proxies: []const u8 = "",
    /// 重试预算：尝试次数（含首次）与故障切换总时长（毫秒）。
    retry_max_attempts: u32 = 5,
    retry_total_budget_ms: u64 = 45_000,
    /// 出网首字节超时；触发故障切换。
    first_byte_timeout_ms: u64 = 30_000,
    /// 目录热重载间隔（秒）；`0` = 关闭周期重载。内嵌单进程默认 2 秒，
    /// 管理面写入后很快生效。
    reload_secs: u32 = 2,

    pub fn load(a: Allocator, environ: std.process.Environ) Config {
        var env = std.process.Environ.createMap(environ, a) catch @panic("environ map");
        defer env.deinit();

        // 字段默认值即配置默认值（单一事实源）；这里只按环境变量覆盖。
        const initial = Config{};

        return .{
            .max_request_bytes = readInt(usize, &env, gateway_env.max_request_bytes, initial.max_request_bytes),
            .selector = readString(a, &env, gateway_env.selector, "p2c"),
            .sticky_enabled = readBool(&env, gateway_env.sticky, true),
            .digest_enabled = readBool(&env, gateway_env.digest, false),
            .response_cache_ttl_secs = readInt(u32, &env, gateway_env.cache_ttl_secs, 0),
            .token_tpm_default = readInt(u64, &env, gateway_env.token_tpm, 0),
            .ratelimit_max_requests = readInt(u32, &env, gateway_env.ratelimit_max, 1_000),
            .ratelimit_window_seconds = readInt(u32, &env, gateway_env.ratelimit_window, 60),
            .global_max_concurrency = readInt(u32, &env, gateway_env.max_concurrency, 64),
            .trusted_proxies = readString(a, &env, gateway_env.trusted_proxies, ""),
            .retry_max_attempts = readInt(u32, &env, gateway_env.retry_attempts, 5),
            .retry_total_budget_ms = readInt(u64, &env, gateway_env.retry_budget_ms, 45_000),
            .first_byte_timeout_ms = readInt(u64, &env, gateway_env.first_byte_ms, 30_000),
            .reload_secs = readInt(u32, &env, gateway_env.reload_secs, initial.reload_secs),
        };
    }
};

/// 复制到 `a` 的环境变量值；空值视为未设置，因此已导出但为空的
/// 变量回落到默认值，而不是使用空值。
fn readString(a: Allocator, env: *const std.process.Environ.Map, key: []const u8, fallback: []const u8) []const u8 {
    const raw = env.get(key) orelse return fallback;
    if (raw.len == 0) return fallback;
    return a.dupe(u8, raw) catch fallback;
}

fn readInt(comptime T: type, env: *const std.process.Environ.Map, key: []const u8, fallback: T) T {
    const raw = env.get(key) orelse return fallback;
    if (raw.len == 0) return fallback;
    return std.fmt.parseInt(T, raw, 10) catch fallback;
}

fn readBool(env: *const std.process.Environ.Map, key: []const u8, fallback: bool) bool {
    const raw = env.get(key) orelse return fallback;
    if (raw.len == 0) return fallback;
    if (std.mem.eql(u8, raw, "1") or std.ascii.eqlIgnoreCase(raw, "true")) return true;
    if (std.mem.eql(u8, raw, "0") or std.ascii.eqlIgnoreCase(raw, "false")) return false;
    return fallback;
}
