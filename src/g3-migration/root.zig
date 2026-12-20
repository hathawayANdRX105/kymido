//! 产品只选择业务 schema，不定义 SQL、版本号或账本名称。
const std = @import("std");
const db = @import("db");
const model = @import("model");
const presets = @import("presets");
const Runtime = @import("db_runtime").Runtime;

/// 包根同时提供本域迁移账本与清单，产品只决定装配哪些业务。
/// 模型管理包根一次应用 model_migrations 账本；不重复 apply。
const selected = .{
    model,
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

test "apply 应用 model 与 presets 账本，重复调用幂等" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var runtime = try Runtime.open(a, std.testing.io, ":memory:");
    defer runtime.close();

    try apply(a, &runtime);
    try apply(a, &runtime);

    const model_rows = try runtime.query(a, "SELECT COUNT(*) AS n FROM model_migrations", .{});
    try std.testing.expectEqual(@as(i64, 5), try model_rows[0].getInt("n"));
    const preset_rows = try runtime.query(a, "SELECT COUNT(*) AS n FROM presets_migrations", .{});
    try std.testing.expectEqual(@as(i64, 1), try preset_rows[0].getInt("n"));
    // 两个业务域的表都建立。
    const tables = try runtime.query(a, "SELECT COUNT(*) AS n FROM sqlite_master WHERE type = 'table' AND name IN ('channel','api_models','presets','usage_logs')", .{});
    try std.testing.expectEqual(@as(i64, 4), try tables[0].getInt("n"));
}
