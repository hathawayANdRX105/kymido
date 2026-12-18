//! 产品只选择业务 schema，不定义 SQL、版本号或账本名称。
const std = @import("std");
const db = @import("db");
const reply = @import("reply");
const presets = @import("presets");
const Runtime = @import("db_runtime").Runtime;

/// 包根同时提供本域迁移账本与清单，产品只决定装配哪些业务。
/// Reply 包根一次应用 relay 账本；不重复 apply。
const selected = .{
    reply,
    presets,
};

/// 在启动连接上升级选中的业务；账本与顺序由各业务根决定。
pub fn applyConnection(allocator: std.mem.Allocator, conn: *db.engine.Conn) !void {
    inline for (selected) |domain| try domain.apply(allocator, conn);
}

/// 所有业务迁移成功后才允许产品开始接受请求。
pub fn apply(allocator: std.mem.Allocator, runtime: *Runtime) !void {
    var connection = try runtime.pool.acquire();
    defer runtime.pool.release(connection);
    try applyConnection(allocator, &connection);
}
