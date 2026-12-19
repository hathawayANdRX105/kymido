//! sqlite —— 嵌入式引擎实现。
//!
//! 嵌入式引擎：零部署（一个文件）、单写入者、WAL 读者。
//! 由 `engine` 构建选项在编译期选定。
//!
//! 底层 handle/prepare/bind/step 的唯一实现在 sqlite_connection.zig
//! （服务端引擎与内置 Harness 共享同一驱动，C 绑定只有 sqlite_c.zig
//! 一份）；本文件只保留服务端语义：dialect 能力、comptime 元组绑定、
//! 绑定数量校验、db.Value 行投影与单连接池。`Pool` 拥有连接，
//! `Conn` 是请求租约。

const std = @import("std");
// Zig 0.17 移除了 @cImport（"invalid builtin function"）；头文件
// 用 `zig translate-c` 翻译一次，产物 vendored 在 sqlite_c.zig。
// 重新生成命令：zig translate-c /usr/include/sqlite3.h > packages/core/src/db/sqlite_c.zig
// （sqlite3.h 只在翻译时需要；链接使用 -lsqlite3）。
const native = @import("foundation_sqlite");
const db = @import("root.zig");

pub const dialect_name = "sqlite";
pub const Error = error{ DbOpenFailed, DbPrepareFailed, DbExecFailed, OutOfMemory };

/// SQLite 的 SQL 能力实现。
pub const placeholder = sqlitePlaceholder;
pub const now = sqliteNow;
pub const ilike = sqliteIlike;
/// SQLite 没有类型化占位符；该能力按设计缺省。
pub const placeholder_typed: ?db.PlaceholderTyped = null;

fn sqlitePlaceholder(n: usize, buf: []u8) []const u8 {
    return std.fmt.bufPrint(buf, "?{d}", .{n}) catch "?";
}

fn sqliteNow() []const u8 {
    return "strftime('%Y-%m-%dT%H:%M:%fZ','now')";
}

fn sqliteIlike() []const u8 {
    return "LIKE";
}

pub fn optionalTextEq(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("(? = '' OR {s} = ?)", .{column});
}

pub fn optionalTimeGte(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("(? = '' OR datetime({s}) >= datetime(?))", .{column});
}

pub fn optionalTimeLte(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("(? = '' OR datetime({s}) <= datetime(?))", .{column});
}

pub fn timeGte(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("datetime({s}) >= datetime(?)", .{column});
}

pub fn timeLte(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("datetime({s}) <= datetime(?)", .{column});
}

pub fn withinDays(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("{s} >= datetime('now', printf('-%d days', ?))", .{column});
}

pub fn sinceDays(comptime column: []const u8, comptime days: usize) []const u8 {
    return std.fmt.comptimePrint("{s} >= datetime('now', '-{d} days')", .{ column, days });
}

pub fn dayBucket(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("date({s})", .{column});
}

pub fn afterNow(comptime column: []const u8) []const u8 {
    return std.fmt.comptimePrint("{s} > {s}", .{ column, now() });
}

// ---------------------------------------------------------------------------
// 连接与池
// ---------------------------------------------------------------------------

/// 服务端连接：共享原生驱动之上的薄封装。
/// 打开/prepare/bind/step/列读取全部委托 sqlite_connection.Conn。
pub const Conn = struct {
    native_conn: native.Conn,

    /// 打开（文件不存在则创建），启用 WAL 以支持并发读者。
    pub fn open(a: std.mem.Allocator, path: []const u8) Error!Conn {
        return .{ .native_conn = native.Conn.open(a, path, .{}) catch |e| return legacyExecError(e) };
    }

    pub fn close(self: *Conn) void {
        self.native_conn.close();
    }

    /// 执行带文本绑定参数的语句；返回受影响行数。
    /// 执行（可能多语句的）SQL；返回受影响行
    /// 总数。`args` 是通过 sqlite3_bind_* 绑定的原生值 comptime 元组。
    /// SQL 缓冲来自 conn 持有的 allocator（与改动前一致），逐语句
    /// 分配并即时释放，不再为每条语句累积副本。
    pub fn exec(self: *Conn, sql: []const u8, args: anytype) Error!u64 {
        var total: u64 = 0;
        var rest = sql;
        while (rest.len > 0) {
            // 长度必须在 `rest` 被推进到下一条语句之前固定；释放时再读
            // `rest.len` 会得到更短的切片，每次 exec 都漏掉一块。
            const sql_size = rest.len;
            const csql = try self.native_conn.allocator.allocSentinel(u8, sql_size, 0);
            // `csql` 是 [:0]u8：free 会连同哨兵一起释放（sql_size + 1 字节），
            // 切掉哨兵的 csql[0..sql_size] 会与分配长度不符。
            defer self.native_conn.allocator.free(csql);
            @memcpy(csql, rest);
            var maybe_stmt: ?native.Stmt = null;
            const consumed = self.native_conn.prepareTail(csql, &maybe_stmt) catch |e| return legacyExecError(e);

            if (maybe_stmt) |*stmt| {
                defer stmt.deinit();
                // PG 驱动在参数数量不符时返回错误；SQLite 会把
                // 未绑定参数静默视为 NULL，因此必须显式拒绝，
                // 否则少传一个参数会把过滤条件变成 NULL 比较。
                if (!parameterCountOk(stmt, args.len, rest)) return error.DbPrepareFailed;
                stmt.bindArgs(args) catch |e| return legacyExecError(e);
                stmt.stepDone() catch |e| return legacyExecError(e);
                total += @intCast(self.native_conn.changes());
            }

            if (consumed <= 0) break;
            rest = rest[consumed..];
            rest = std.mem.trim(u8, rest, " \t\r\n;");
            if (rest.len == 0) break;
        }
        return total;
    }

    pub fn rollback(self: *Conn) Error!void {
        _ = try self.exec("ROLLBACK", .{});
    }

    /// 执行查询；返回复制进 `a` 的每一行。`args` 是
    /// 原生值的 comptime 元组（契约同 exec）。
    pub fn query(self: *Conn, a: std.mem.Allocator, sql: []const u8, args: anytype) Error![]db.Row {
        // 同 exec：整片（含哨兵）释放，长度与分配一致。
        const csql = try a.allocSentinel(u8, sql.len, 0);
        defer a.free(csql);
        @memcpy(csql, sql);
        var maybe_stmt: ?native.Stmt = null;
        _ = self.native_conn.prepareTail(csql, &maybe_stmt) catch |e| return legacyExecError(e);
        const stmt = &maybe_stmt.?;
        defer stmt.deinit();

        // 同 exec：SQLite 默认把缺失参数绑定为 NULL，必须与 PG 一样
        // 显式拒绝数量不符，避免可选过滤静默失效。
        if (!parameterCountOk(stmt, args.len, sql)) return error.DbPrepareFailed;
        stmt.bindArgs(args) catch |e| return legacyExecError(e);

        var rows: std.ArrayList(db.Row) = .empty;
        while (try stepRow(stmt)) {
            const col_count = stmt.columnCount();
            const names = try a.alloc([]const u8, col_count);
            const values = try a.alloc(db.Value, col_count);
            for (0..col_count) |i| {
                // sqlite3_column_name 的指针会被下一次
                // step/finalize 失效；行比语句活得久，因此要 dup。
                const cname = stmt.columnName(i);
                names[i] = a.dupe(u8, cname) catch "";
                values[i] = columnValue(stmt, @intCast(i), a);
            }
            try rows.append(a, .{ .names = names, .values = values });
        }
        return try rows.toOwnedSlice(a);
    }
};

/// 占位符数量与参数数量一致；不一致打印诊断（保留原失败输出格式）。
fn parameterCountOk(stmt: *native.Stmt, arg_count: usize, sql: []const u8) bool {
    const parameter_count = stmt.parameterCount();
    if (parameter_count == @as(c_int, @intCast(arg_count))) return true;
    std.debug.print("sqlite bind mismatch: {d} placeholders, {d} args\nsql: {s}\n", .{ parameter_count, arg_count, sql });
    return false;
}

fn columnValue(stmt: *native.Stmt, i: c_int, a: std.mem.Allocator) db.Value {
    return switch (stmt.columnKind(i)) {
        .integer => .{ .int = stmt.columnInt(i) },
        .float => .{ .real = stmt.columnDouble(i) },
        .text => .{ .text = stmt.columnText(a, i) catch "" },
        .null_value, .other => .null,
    };
}

/// 服务端边界的失败折叠：驱动层 SQLITE_BUSY/LOCKED 归类为 DbBusy，
/// 但业务错误集（UpdateError/LoginError 等）不接收它；迁移前的
/// 实现把所有 step 失败都折叠为 DbExecFailed，PG 引擎边界同样
/// 把一切折叠为 DbExecFailed。这里恢复同一语义，保持服务器
/// API/错误面不变。其余错误（DbPrepareFailed/OutOfMemory 等）原样透出。
fn legacyExecError(e: native.Error) Error {
    return switch (e) {
        error.DbBusy => error.DbExecFailed,
        error.DbOpenFailed => error.DbOpenFailed,
        error.DbPrepareFailed => error.DbPrepareFailed,
        error.DbExecFailed => error.DbExecFailed,
        error.OutOfMemory => error.OutOfMemory,
    };
}

/// query 行循环专用：step 失败按服务端边界折叠 DbBusy。
fn stepRow(stmt: *native.Stmt) Error!bool {
    return stmt.step() catch |e| legacyExecError(e);
}

/// SQLite 只保留一个连接。互斥锁使请求租约互斥，
/// 因此多语句事务不会在共享句柄上交错执行。
pub const Pool = struct {
    conn: Conn,
    io: std.Io,
    mutex: std.Io.Mutex = .init,
    /// 租约状态用原子量保存：只读观测（systemInfo）必须无锁读取，
    /// 否则在持有租约的请求里再次加锁会自锁。
    held: std.atomic.Value(bool) = .init(false),

    pub fn init(a: std.mem.Allocator, io: std.Io, target: []const u8) !Pool {
        return .{ .conn = try Conn.open(a, target), .io = io };
    }

    pub fn deinit(self: *Pool) void {
        self.conn.close();
    }

    pub fn acquire(self: *Pool) !Conn {
        self.mutex.lockUncancelable(self.io);
        self.held.store(true, .release);
        return self.conn;
    }

    pub fn release(self: *Pool, _: Conn) void {
        std.debug.assert(self.held.load(.acquire)); // 非本持有者释放或重复释放会解锁另一线程的租约
        self.held.store(false, .release);
        self.mutex.unlock(self.io);
    }
};

test "SQLite 存储能力" {
    var buf: [16]u8 = undefined;
    try std.testing.expectEqualStrings("?1", placeholder(1, &buf));
    try std.testing.expectEqualStrings("strftime('%Y-%m-%dT%H:%M:%fZ','now')", now());
    try std.testing.expectEqualStrings("LIKE", ilike());
    try std.testing.expect(placeholder_typed == null);
}

test "`conn` 可打开真实数据库、执行语句并查询" {
    // 用 arena 而非 testing 分配器：libsqlite3 保留进程级
    // 缓存（lookaside、schema），它在自己的关闭路径上释放，
    // SafeAllocator 看不到——按分配统计的泄漏核算会
    // 误报。本测试只对驱动的正确性负责。
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var conn = try Conn.open(a, ":memory:");
    defer conn.close();

    // 执行 DDL
    const n = try conn.exec(
        "CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
        .{},
    );
    _ = n;
    // 带参数执行 insert
    const inserted = try conn.exec("INSERT INTO t (name) VALUES (?1)", .{"main"});
    try std.testing.expectEqual(@as(u64, 1), inserted);
    // 带参数查询
    const rows = try conn.query(a, "SELECT id, name FROM t WHERE name = ?1", .{"main"});
    try std.testing.expectEqual(@as(usize, 1), rows.len);
    try std.testing.expectEqualStrings("main", try rows[0].getText("name"));
    db.freeRows(a, rows);
    // 未命中
    const none = try conn.query(a, "SELECT id FROM t WHERE name = ?1", .{"nope"});
    try std.testing.expectEqual(@as(usize, 0), none.len);
    db.freeRows(a, none);
}

test "SQLite 绑定参数数量与占位符不符时拒绝" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var conn = try Conn.open(a, ":memory:");
    defer conn.close();
    _ = try conn.exec("CREATE TABLE bind_arity (a TEXT, b TEXT)", .{});

    // 少传一个参数：不能让 SQLite 把缺失参数默认成 NULL。
    try std.testing.expectError(
        error.DbPrepareFailed,
        conn.exec("INSERT INTO bind_arity (a, b) VALUES (?1, ?2)", .{"only"}),
    );
    // 多传一个参数：同样拒绝，避免多余参数被静默忽略。
    try std.testing.expectError(
        error.DbPrepareFailed,
        conn.exec("INSERT INTO bind_arity (a) VALUES (?1)", .{ "one", "two" }),
    );
    try std.testing.expectError(
        error.DbPrepareFailed,
        conn.query(a, "SELECT ?1", .{ "one", "two" }),
    );
    try std.testing.expectError(
        error.DbPrepareFailed,
        conn.query(a, "SELECT a FROM bind_arity WHERE a = ?1 AND b = ?2", .{"one"}),
    );

    // 正确数量仍正常绑定，证明校验没有误伤现有调用。
    _ = try conn.exec("INSERT INTO bind_arity (a, b) VALUES (?1, ?2)", .{ "ok", "fine" });
    const rows = try conn.query(a, "SELECT a, b FROM bind_arity WHERE a = ?1", .{"ok"});
    defer db.freeRows(a, rows);
    try std.testing.expectEqual(@as(usize, 1), rows.len);
    try std.testing.expectEqualStrings("fine", try rows[0].getText("b"));
}
