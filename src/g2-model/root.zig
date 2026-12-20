//! 模型管理面（g2-model）：渠道、模型、价格、探针、用量与目录。
//! 聚合服务、路由与本包迁移账本，产品只选择需要的业务。
//!
//! 单进程形态下不再提供 `/api/gateway/*` 控制面 HTTP：内嵌网关直接调用
//! `gateway_catalog.load` 读取同进程目录快照，并通过 `usage.recordGatewayEvent`
//! 回写结算事件。
//!
//! 计费是独立业务包 `packages/billing`：reply 不导入 billing，billing 也不
//! 依赖 relay 实现。两者只在需要跨域时通过装配侧注入的函数指针协作。

const std = @import("std");
const db = @import("db");
const dto_mod = @import("dto.zig");
pub const dto = dto_mod;
const migration = @import("migration");
const schema = @import("migrations");

pub const channel = @import("channel_service.zig");
pub const model = @import("model_service.zig");
pub const monitor = @import("monitor_service.zig");
pub const upstream_probe = @import("upstream_probe.zig");
pub const gateway_catalog = @import("gateway_catalog.zig");
pub const usage = @import("usage_service.zig");

/// 本域迁移清单，按应用顺序排列，SQL 文件在 `src/migrations/`。
pub const all = schema.all;

/// 应用 relay 账本未执行的迁移，失败时回滚当前迁移及其版本记录。
pub fn apply(allocator: std.mem.Allocator, conn: *db.engine.Conn) !void {
    try migration.run("relay_migrations", conn, allocator, &all);
}

pub const routes = channel.routes ++ model.routes ++ monitor.routes ++ usage.routes;

test {
    _ = channel;
    _ = model;
    _ = monitor;
    _ = upstream_probe;
    _ = gateway_catalog;
    _ = usage;
}
