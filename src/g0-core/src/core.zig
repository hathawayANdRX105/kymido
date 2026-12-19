const std = @import("std");

/// core —— 跨层共享的内部领域词汇。
///
/// 不在传输线上：线上形状放在 `dto`。本模块只负责两件
/// 需要多个层达成一致的事：镜像数据库行的记录类型，
/// 以及数据面与管理面都要转换成的
/// 错误码词汇。
///
/// 层规则（由 build.zig 的 import 图强制）：
///   core  -> 仅依赖 std
///   dto   -> 依赖 core
///   db    -> 依赖 core
///   config-> 依赖 core、db
///   api   -> 依赖 core、dto、db、config
///   server-> 依赖 api
///   main  -> 依赖全部（组合根，唯一允许把各层接起来的地方）
/// 一个持久化实体。每张表一个 struct；`db` 返回这些类型。
pub const Channel = struct {
    key: []const u8,
    name: []const u8,
    channel_type: []const u8,
    base_url: []const u8,
    key_count: u32,
    groups: []const []const u8 = &.{},
    weight: i32,
    status: i16,
    /// 渠道记录持有的不透明 JSON blob。
    tags: std.json.Value = .null,
    settings: std.json.Value = .null,
    test_model: ?[]const u8 = null,
    remark: []const u8 = "",
    created_at: []const u8 = "",
    updated_at: []const u8 = "",
};

/// 管理面的用户。
pub const User = struct {
    key: []const u8,
    username: []const u8,
    display_name: []const u8,
    email: []const u8,
    role: i16,
    status: i16,
    quota: i64,
    used_quota: i64,
    auth_version: i64,
};

/// 一条注册验证码记录：仅持久化带密钥的摘要与投递/过期元数据。
pub const EmailVerification = struct {
    email: []const u8,
    code_hash: []const u8,
    expires_at: []const u8,
    sent_at: []const u8,
    attempts: i64,
    created_at: []const u8,
};

/// 归一化的错误词汇。每一层都把自己的失败映射到
/// 这些码上，客户端因此只看到一张表。
pub const Code = enum {
    // 4xx —— 客户端必须先改变某些东西才能重试。
    invalid_api_key,
    token_expired,
    insufficient_quota,
    model_forbidden,
    rate_limited,
    no_candidate,
    bad_request,
    forbidden,
    not_found,
    conflict,
    unauthorized,

    // 5xx —— 服务端失败。
    upstream_error,
    catalog_not_ready,
    internal,

    /// 该码对应的 HTTP 状态码。
    pub fn status(self: Code) u16 {
        return switch (self) {
            .invalid_api_key, .token_expired, .unauthorized => 401,
            .insufficient_quota => 402,
            .model_forbidden, .forbidden => 403,
            .bad_request => 400,
            .not_found, .no_candidate => 404,
            .conflict => 409,
            .rate_limited => 429,
            .upstream_error => 502,
            .catalog_not_ready => 503,
            .internal => 500,
        };
    }

    /// 请求换一个上游是否可能成功。
    pub fn retryable(self: Code) bool {
        return switch (self) {
            .rate_limited, .upstream_error, .catalog_not_ready => true,
            else => false,
        };
    }
};

/// 携带错误码与人类可读消息的领域失败。
pub const Error = struct {
    code: Code,
    message: []const u8,

    pub fn status(self: Error) u16 {
        return self.code.status();
    }
};

test "错误码映射到状态码" {
    try std.testing.expectEqual(@as(u16, 401), Code.token_expired.status());
    try std.testing.expectEqual(@as(u16, 402), Code.insufficient_quota.status());
    try std.testing.expectEqual(@as(u16, 429), Code.rate_limited.status());
    try std.testing.expectEqual(@as(u16, 502), Code.upstream_error.status());
    try std.testing.expectEqual(@as(u16, 500), Code.internal.status());
}

test "只有瞬时错误码可重试" {
    try std.testing.expect(Code.rate_limited.retryable());
    try std.testing.expect(Code.upstream_error.retryable());
    try std.testing.expect(!Code.invalid_api_key.retryable());
    try std.testing.expect(!Code.bad_request.retryable());
}

test "渠道记录可从 JSON 解码" {
    const parsed = try std.json.parseFromSliceLeaky(
        Channel,
        std.testing.allocator,
        "{\"key\":\"c1\",\"name\":\"main\",\"channel_type\":\"openai\",\"base_url\":\"http://x\",\"key_count\":1,\"status\":1,\"weight\":10}",
        .{ .ignore_unknown_fields = true },
    );
    try std.testing.expectEqualStrings("main", parsed.name);
    try std.testing.expectEqual(@as(i32, 10), parsed.weight);
}

/// uuid v7 文本键：毫秒时间戳（48 位）+ 随机位，时间有序 → B-tree 索引
/// 局部性好。全库主键统一用这一个生成器（历史上 7 个 service 各抄一份，
/// 且 v4/v7 混用，已收敛于此）。
/// linux 用 getrandom 作熵源；非 linux 平台回退确定性前缀（仅测试用）。
pub fn newKey(a: std.mem.Allocator) ![]const u8 {
    var bytes: [16]u8 = undefined;
    if (comptime @import("builtin").os.tag == .linux) {
        const got = std.os.linux.getrandom(bytes[6..], 10, 0);
        if (got != 10) return error.KeyGenFailed;
        std.mem.writeInt(u48, bytes[0..6], @truncate(@as(u64, @bitCast(nowMs()))), .big);
    } else {
        for (&bytes, 0..) |*b, i| b.* = @truncate(i *% 2654435761 +% 0x9e3779b9);
    }
    bytes[6] = 0x70 | (bytes[6] & 0x0f); // 版本 7
    bytes[8] = 0x80 | (bytes[8] & 0x3f); // 变体
    const out = try a.alloc(u8, 36);
    _ = std.fmt.bufPrint(out, "{s}-{s}-{s}-{s}-{s}", .{
        std.fmt.bytesToHex(bytes[0..4].*, .lower),
        std.fmt.bytesToHex(bytes[4..6].*, .lower),
        std.fmt.bytesToHex(bytes[6..8].*, .lower),
        std.fmt.bytesToHex(bytes[8..10].*, .lower),
        std.fmt.bytesToHex(bytes[10..16].*, .lower),
    }) catch unreachable;
    return out;
}

/// 毫秒墙钟。std 0.17 把时钟收进 Io；跨层共享键生成器需要它，
/// 与 auth_service.iatNow 同款直连 syscall（x86_64 linux）。
fn nowMs() i64 {
    if (comptime @import("builtin").os.tag == .linux and @import("builtin").cpu.arch == .x86_64) {
        var ts: [2]u64 = .{ 0, 0 };
        const rc = std.os.linux.syscall2(.clock_gettime, 0, @intFromPtr(&ts));
        if (rc == 0) return @intCast(ts[0] * 1000 + ts[1] / 1_000_000);
    }
    return 0;
}
