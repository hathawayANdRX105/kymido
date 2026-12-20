//! 引擎无关的迁移执行器；版本账本由调用它的业务域单独命名。
const std = @import("std");
const db = @import("db");

pub const Migration = struct {
    version: []const u8,
    sql: []const u8,
};

/// 在业务账本中逐条应用未记录的迁移，失败时回滚当前迁移及其版本记录。
pub fn run(comptime ledger_table: []const u8, conn: *db.engine.Conn, allocator: std.mem.Allocator, list: []const Migration) !void {
    comptime validateIdentifier(ledger_table);

    // 账本只记录已应用版本；DDL 与版本行写在同一个事务里。
    const create_ledger = comptime std.fmt.comptimePrint(
        "CREATE TABLE IF NOT EXISTS {s} (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)",
        .{ledger_table},
    );
    const select_version = comptime db.sql(std.fmt.comptimePrint(
        "SELECT version FROM {s} WHERE version = ?",
        .{ledger_table},
    ));
    const insert_version = comptime db.sql(std.fmt.comptimePrint(
        "INSERT INTO {s} (version, applied_at) VALUES (?, {{now}}) ON CONFLICT (version) DO NOTHING",
        .{ledger_table},
    ));

    _ = try conn.exec(create_ledger, .{});
    for (list) |entry| {
        if (try hasVersion(conn, allocator, select_version, entry.version)) continue;

        _ = try conn.exec("BEGIN", .{});
        errdefer conn.rollback() catch {};
        _ = conn.exec(entry.sql, .{}) catch return error.MigrationFailed;
        _ = try conn.exec(insert_version, .{entry.version});
        _ = conn.exec("COMMIT", .{}) catch return error.MigrationFailed;
    }
}

fn hasVersion(conn: *db.engine.Conn, allocator: std.mem.Allocator, sql: []const u8, version: []const u8) !bool {
    const rows = try conn.query(allocator, sql, .{version});
    defer db.freeRows(allocator, rows);
    return rows.len != 0;
}

fn validateIdentifier(comptime name: []const u8) void {
    if (name.len == 0) @compileError("migration ledger name must not be empty");
    for (name) |byte| {
        if (!(std.ascii.isAlphanumeric(byte) or byte == '_'))
            @compileError("migration ledger name must be a SQL identifier");
    }
}
