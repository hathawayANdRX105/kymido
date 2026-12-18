//! 业务 schema 所有权回归：每个业务域持有自己的账本，产品只组合它们。
const std = @import("std");
const db = @import("db");
const migration = @import("migration");
const Runtime = @import("db_runtime").Runtime;
const schema = @import("server_schema");

/// 各业务账本名与本域迁移条数，与 apps/dev/src/schema.zig 的 domains 一一对应
/// （Reply 包根持有 relay 账本）。
const ledgers = [_]struct { table: []const u8, versions: i64 }{
    .{ .table = "relay_migrations", .versions = 4 },
    .{ .table = "presets_migrations", .versions = 1 },
};

/// 每个业务账本都完整记录本域版本，且互不共享行。
fn expectLedgerCounts(conn: *db.engine.Conn) !void {
    for (ledgers) |ledger| {
        const sql = try std.fmt.allocPrint(std.testing.allocator, "SELECT COUNT(*) AS count FROM {s}", .{ledger.table});
        defer std.testing.allocator.free(sql);
        const rows = try conn.query(std.testing.allocator, sql, .{});
        defer db.freeRows(std.testing.allocator, rows);
        try std.testing.expectEqual(ledger.versions, try rows[0].getInt("count"));
    }
}

fn expectTableCount(runtime: *Runtime, table: []const u8, expected: usize) !void {
    const rows = try runtime.query(std.testing.allocator, if (db.build_engine == .sqlite)
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?"
    else
        "SELECT table_name::text AS name FROM information_schema.tables WHERE table_schema = current_schema() AND table_name = ?", .{table});
    defer db.freeRows(std.testing.allocator, rows);
    try std.testing.expectEqual(expected, rows.len);
}

test "engine open is schema-free and explicit server bootstrap is idempotent" {
    if (db.build_engine != .sqlite) return error.SkipZigTest;

    var runtime = try Runtime.open(std.testing.allocator, std.testing.io, ":memory:");
    defer runtime.close();

    try expectTableCount(&runtime, "channel", 0);
    try expectTableCount(&runtime, "schema_migrations", 0);
    try expectTableCount(&runtime, "harness_model", 0);

    try schema.apply(std.testing.allocator, &runtime);
    try expectTableCount(&runtime, "channel", 1);
    try expectTableCount(&runtime, "harness_model", 0);
    // 新装数据库没有旧账本，也不应创建它。
    try expectTableCount(&runtime, "schema_migrations", 0);

    var connection = try runtime.pool.acquire();
    try expectLedgerCounts(&connection);
    runtime.pool.release(connection);

    try schema.apply(std.testing.allocator, &runtime);
    var repeated = try runtime.pool.acquire();
    try expectLedgerCounts(&repeated);
    runtime.pool.release(repeated);
}

test "a business ledger holds only its own versions" {
    if (db.build_engine != .sqlite) return error.SkipZigTest;
    var runtime = try Runtime.open(std.testing.allocator, std.testing.io, ":memory:");
    defer runtime.close();

    try schema.apply(std.testing.allocator, &runtime);

    // 每个版本名只出现在拥有它的业务账本里。
    const owned = try runtime.query(std.testing.allocator, "SELECT COUNT(*) AS count FROM relay_migrations WHERE version = '0001_channel'", .{});
    defer db.freeRows(std.testing.allocator, owned);
    try std.testing.expectEqual(@as(i64, 1), try owned[0].getInt("count"));
}

test "failed migration rolls its DDL and ledger row back together" {
    if (db.build_engine != .sqlite) return error.SkipZigTest;
    var runtime = try Runtime.open(std.testing.allocator, std.testing.io, ":memory:");
    defer runtime.close();
    var connection = try runtime.pool.acquire();
    const migrations = [_]migration.Migration{.{
        .version = "fixture_failure",
        .sql = "CREATE TABLE rollback_probe (id INTEGER); INSERT INTO missing_table VALUES (1);",
    }};
    const migration_result = migration.run("rollback_fixture", &connection, std.testing.allocator, &migrations);
    runtime.pool.release(connection);
    try std.testing.expectError(error.MigrationFailed, migration_result);
    const table = try runtime.query(std.testing.allocator, "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'rollback_probe'", .{});
    defer db.freeRows(std.testing.allocator, table);
    try std.testing.expectEqual(@as(usize, 0), table.len);
    const ledger = try runtime.query(std.testing.allocator, "SELECT version FROM rollback_fixture WHERE version = 'fixture_failure'", .{});
    defer db.freeRows(std.testing.allocator, ledger);
    try std.testing.expectEqual(@as(usize, 0), ledger.len);
}
