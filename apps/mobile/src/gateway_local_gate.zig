//! 本地网关进程的合成身份闸门。
//!
//! harness-only 形态没有 user/token 表：调用方（同机进程）已经完成授权，这里
//! 填入一个合成的本地 token（baseline 分组 `default`），让 forward 阶段有路由身份。
const std = @import("std");
const gateway_core = @import("gateway_core");
const gateway_gate = @import("gateway_gate");

pub const LocalAuthGate = struct {
    pub fn name(_: *LocalAuthGate) []const u8 {
        return "local-auth";
    }

    pub fn check(_: *LocalAuthGate, gate_ctx: *gateway_gate.GateCtx) anyerror!?gateway_gate.Rejection {
        const a = gate_ctx.allocator;
        const id = try a.dupe(u8, "local");
        errdefer a.free(id);
        const user_key = try a.dupe(u8, "local");
        errdefer a.free(user_key);
        const group = try a.dupe(u8, gateway_core.gate.pricing_baseline_group);
        errdefer a.free(group);
        gate_ctx.token = .{
            .id = id,
            .user_key = user_key,
            .user_id = 0,
            .id_hash = @splat(0),
            .group = group,
            .enabled = true,
            .expires_at = null,
            .allowed_models = null,
            .auth_version = 0,
        };
        return null;
    }
};
