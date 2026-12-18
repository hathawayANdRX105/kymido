//! presets 业务（通用配置预设）的唯一目录入口：所有可复用预设文本与结构化配置。
//! 聚合服务、路由与本包迁移账本，产品只选择需要的业务。

const std = @import("std");
const db = @import("db");
const migration = @import("migration");
const schema = @import("migrations");

pub const service = @import("preset_service.zig");

/// 本域迁移清单，按应用顺序排列，SQL 文件在 `src/migrations/`。
pub const all = schema.all;

/// 应用本域未执行的迁移，失败时回滚当前迁移及其版本记录。
pub fn apply(allocator: std.mem.Allocator, conn: *db.engine.Conn) !void {
    try migration.run("presets_migrations", conn, allocator, &all);
}

pub const routes = service.routes;

test {
    _ = service;
}
