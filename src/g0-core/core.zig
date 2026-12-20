const std = @import("std");

/// Harness 共享契约（记录、工具、模型接口、上下文参数）已收回到 foundation。
pub const harness_types = @import("harness_types/root.zig");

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

