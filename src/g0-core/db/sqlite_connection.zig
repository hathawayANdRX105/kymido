//! SQLite 原生连接驱动：服务端引擎与内置 Harness 共享的唯一底层实现。
//!
//! `sqlite.zig` 的服务端 Conn/Pool 与本目录的 C 绑定
//! （`sqlite_c.zig`，`zig translate-c /usr/include/sqlite3.h` 产物）
//! 都构建在本文件之上：打开、prepare、bind、step、列读取只有这一份，
//! 不允许再出现第二套 handle/prepare 实现。
//!
//! 线程模型：一个 `Conn` 不是线程安全的；调用方
//! （服务端 Pool、Harness Storage）用自己的互斥锁串行化。
//!
//! 打开策略 `OpenOptions` 保留两条既有路径的全部细节：
//!   * 服务端：WAL + foreign_keys，语句缓冲用显式 allocator；
//!   * Harness：WAL + synchronous=FULL + foreign_keys + busy_timeout，
//!     私有 0600 会话库（建库文件由调用方先行创建）。

const std = @import("std");
const c = @import("sqlite_c.zig");

/// 错误集：打开/prepare/执行失败 + 语句缓冲分配失败。SQLITE_BUSY/LOCKED
/// 在执行路径归类为 DbBusy（内置 Harness 依赖它做重试判断）；服务端
/// 封装（packages/core/src/db/sqlite.zig）在边界把它折叠回 DbExecFailed。
pub const Error = error{ DbOpenFailed, DbPrepareFailed, DbExecFailed, DbBusy, OutOfMemory };

/// 连接级 pragmas。busy_timeout 通过 sqlite3_busy_timeout 设置
/// （0 = 不等待）；其余拼成一次 exec。
pub const OpenOptions = struct {
    /// 0 表示不调用 sqlite3_busy_timeout。
    busy_timeout_ms: u32 = 0,
    synchronous_full: bool = false,
    foreign_keys: bool = true,
};

fn mapStepError(rc: c_int) Error {
    return switch (rc) {
        c.SQLITE_BUSY, c.SQLITE_LOCKED => error.DbBusy,
        else => error.DbExecFailed,
    };
}

/// 一个 SQLite 连接。`close` 之前借出的语句都借用它。
pub const Conn = struct {
    handle: *c.sqlite3,
    /// 服务端封装用它做逐语句 SQL 缓冲；驱动自身的 open/prepare
    /// 不持有跨语句缓冲。
    allocator: std.mem.Allocator,

    /// 打开（文件不存在则创建）。打开期临时缓冲在返回前释放。
    pub fn open(a: std.mem.Allocator, path: []const u8, options: OpenOptions) Error!Conn {
        const cpath = try a.allocSentinel(u8, path.len, 0);
        defer a.free(cpath);
        @memcpy(cpath, path);
        var handle: ?*c.sqlite3 = null;
        const flags = c.SQLITE_OPEN_READWRITE | c.SQLITE_OPEN_CREATE | c.SQLITE_OPEN_URI;
        if (c.sqlite3_open_v2(cpath.ptr, &handle, flags, null) != c.SQLITE_OK) {
            if (handle) |h| _ = c.sqlite3_close_v2(h);
            return error.DbOpenFailed;
        }
        const h = handle.?;
        if (options.busy_timeout_ms != 0) _ = c.sqlite3_busy_timeout(h, @intCast(options.busy_timeout_ms));

        // sqlite3_exec 要求 NUL 结尾的 SQL；pragmas 按选项运行时拼接。
        var pragmas: std.ArrayList(u8) = .empty;
        defer pragmas.deinit(a);
        try pragmas.appendSlice(a, "PRAGMA journal_mode=WAL;");
        if (options.synchronous_full) try pragmas.appendSlice(a, " PRAGMA synchronous=FULL;");
        if (options.foreign_keys) try pragmas.appendSlice(a, " PRAGMA foreign_keys=ON;");
        const cpragmas = try pragmas.toOwnedSliceSentinel(a, 0);
        defer a.free(cpragmas);
        if (c.sqlite3_exec(h, cpragmas.ptr, null, null, null) != c.SQLITE_OK) {
            _ = c.sqlite3_close_v2(h);
            return error.DbOpenFailed;
        }
        return .{ .handle = h, .allocator = a };
    }

    pub fn close(self: *Conn) void {
        _ = c.sqlite3_close_v2(self.handle);
        self.handle = undefined;
    }

    pub fn errmsg(self: *Conn) []const u8 {
        return std.mem.span(c.sqlite3_errmsg(self.handle));
    }

    /// 执行不带绑定参数的 SQL；一条 SQL 文本允许多条语句（DDL /
    /// 事务控制），逐条 prepare/step 直到全部执行——保持旧
    /// `sqlite3_exec` 的多语句行为。SQL 缓冲由驱动复制、用完即还，
    /// 不跨语句累积。prepare 失败报 DbPrepareFailed，执行失败按 rc
    /// 归类（BUSY/LOCKED → DbBusy，其余 → DbExecFailed）。
    pub fn exec(self: *Conn, sql: []const u8) Error!void {
        const csql = self.dupSql(sql) catch return error.DbExecFailed;
        defer self.allocator.free(csql);
        var rest: [:0]const u8 = csql;
        while (true) {
            var handle: ?*c.sqlite3_stmt = null;
            var tail: [*c]const u8 = null;
            if (c.sqlite3_prepare_v2(self.handle, rest.ptr, @intCast(rest.len + 1), &handle, &tail) != c.SQLITE_OK) {
                std.debug.print("sqlite exec failed: {s}\n", .{self.errmsg()});
                return error.DbPrepareFailed;
            }
            const stmt = handle orelse break; // 剩余文本只有空白/注释
            defer _ = c.sqlite3_finalize(stmt);
            const rc = c.sqlite3_step(stmt);
            if (rc != c.SQLITE_OK and rc != c.SQLITE_ROW and rc != c.SQLITE_DONE) {
                std.debug.print("sqlite exec failed: {s}\n", .{self.errmsg()});
                return mapStepError(rc);
            }
            const consumed: usize = @intCast(@intFromPtr(tail) - @intFromPtr(rest.ptr));
            // 跳过已消费语句；tail 与缓冲尾之间只剩空白/分号/NUL 时结束。
            // 不 trim NUL 本身：prepare 以哨兵终止，rest.len 不含哨兵。
            const remaining = rest[consumed..];
            if (std.mem.trim(u8, remaining, " \t\r\n;").len == 0) break;
            rest = remaining;
        }
    }

    /// prepare 单条语句。SQL 缓冲由驱动复制并随语句持有，
    /// `Stmt.deinit` 一并释放——调用方不需要管理缓冲生命周期。
    /// SQLite 不复制 SQL 文本（prepare_v2 只解析指针），缓冲必须
    /// 活到 finalize，因此不能把调用方缓冲直接交给语句。
    pub fn prepare(self: *Conn, sql: []const u8) Error!Stmt {
        const csql = try self.dupSql(sql);
        errdefer self.allocator.free(csql);
        var handle: ?*c.sqlite3_stmt = null;
        if (c.sqlite3_prepare_v2(self.handle, csql.ptr, @intCast(csql.len + 1), &handle, null) != c.SQLITE_OK) {
            std.debug.print("sqlite prepare failed: {s}\nsql: {s}\n", .{ self.errmsg(), sql });
            return error.DbPrepareFailed;
        }
        return .{ .handle = handle.?, .conn = self, .sql = csql };
    }

    /// prepare 第一条语句并返回已消费字节数（tail 协议）；`stmt == null`
    /// 表示剩余文本只有空白/注释。`csql` 是调用方持有的 NUL 结尾缓冲，
    /// 必须活到语句 finalize；服务端 exec/query 的多语句循环用它。
    pub fn prepareTail(self: *Conn, csql: [:0]const u8, stmt: *?Stmt) Error!usize {
        var handle: ?*c.sqlite3_stmt = null;
        var tail: [*c]const u8 = null;
        if (c.sqlite3_prepare_v2(self.handle, csql.ptr, @intCast(csql.len + 1), &handle, &tail) != c.SQLITE_OK) {
            std.debug.print("sqlite prepare failed: {s}\nsql: {s}\n", .{ self.errmsg(), csql });
            return error.DbPrepareFailed;
        }
        stmt.* = if (handle) |h| Stmt{ .handle = h, .conn = self, .sql = null } else null;
        return @intCast(@intFromPtr(tail) - @intFromPtr(csql.ptr));
    }

    /// 把 SQL 复制成 NUL 结尾缓冲（SQLite 不复制 SQL 文本，
    /// 缓冲必须活到语句 finalize）。
    fn dupSql(self: *Conn, sql: []const u8) ![:0]u8 {
        const csql = try self.allocator.allocSentinel(u8, sql.len, 0);
        @memcpy(csql, sql);
        return csql;
    }

    /// 上一条 INSERT/UPDATE/DELETE 实际影响的行数。
    /// 用来区分“没有这一行”和“写成功但值相同”的场景。
    pub fn changes(self: *Conn) usize {
        const count = c.sqlite3_changes(self.handle);
        return if (count <= 0) 0 else @intCast(count);
    }

    pub fn userVersion(self: *Conn, a: std.mem.Allocator) Error!i64 {
        // sqlite3_prepare_v2 不复制 SQL 文本，缓冲必须活到语句 finalize。
        // 直接以该缓冲 prepare（不经 prepare/exec 再复制一份），
        // stmt.sql 置 null 让 deinit 不去 free 它，由本函数用同一分配器释放。
        const sql = try a.allocSentinel(u8, "PRAGMA user_version".len, 0);
        defer a.free(sql);
        @memcpy(sql, "PRAGMA user_version");
        var handle: ?*c.sqlite3_stmt = null;
        if (c.sqlite3_prepare_v2(self.handle, sql.ptr, @intCast(sql.len + 1), &handle, null) != c.SQLITE_OK) {
            std.debug.print("sqlite prepare failed: {s}\nsql: {s}\n", .{ self.errmsg(), sql });
            return error.DbPrepareFailed;
        }
        var stmt = Stmt{ .handle = handle.?, .conn = self, .sql = null };
        defer stmt.deinit();
        if (!try stmt.step()) return 0;
        return stmt.columnInt(0);
    }

    pub fn setUserVersion(self: *Conn, a: std.mem.Allocator, version: i64) Error!void {
        var buffer: [64]u8 = undefined;
        const text = std.fmt.bufPrint(&buffer, "PRAGMA user_version = {d}", .{version}) catch return error.DbExecFailed;
        // 同 userVersion：只分配一份 NUL 结尾缓冲并直接 prepare，
        // 不再 allocSentinel 后交给 exec/prepare 再复制一份。
        const sql = try a.allocSentinel(u8, text.len, 0);
        defer a.free(sql);
        @memcpy(sql, text);
        var handle: ?*c.sqlite3_stmt = null;
        if (c.sqlite3_prepare_v2(self.handle, sql.ptr, @intCast(sql.len + 1), &handle, null) != c.SQLITE_OK) {
            std.debug.print("sqlite prepare failed: {s}\nsql: {s}\n", .{ self.errmsg(), sql });
            return error.DbPrepareFailed;
        }
        var stmt = Stmt{ .handle = handle.?, .conn = self, .sql = null };
        defer stmt.deinit();
        try stmt.stepDone();
    }
};

/// 一条预编译语句。bind/column 索引从 0 开始（调用方用列号），
/// bind 参数从 1 开始（SQLite 约定），由调用方传 1-based 索引。
pub const Stmt = struct {
    handle: *c.sqlite3_stmt,
    /// 所属连接；失败诊断打印 errmsg 用。由 prepare 路径填入。
    conn: *Conn,
    /// 驱动持有的 SQL 缓冲（prepareTail 路径为 null，缓冲由调用方管理）。
    sql: ?[:0]u8,

    pub fn deinit(self: *Stmt) void {
        _ = c.sqlite3_finalize(self.handle);
        if (self.sql) |buf| self.conn.allocator.free(buf);
    }

    /// 语句的占位符数量（服务端绑定数量校验用）。
    pub fn parameterCount(self: *Stmt) c_int {
        return c.sqlite3_bind_parameter_count(self.handle);
    }

    pub fn bindNull(self: *Stmt, index: c_int) Error!void {
        if (c.sqlite3_bind_null(self.handle, index) != c.SQLITE_OK) return error.DbExecFailed;
    }

    pub fn bindInt(self: *Stmt, index: c_int, value: i64) Error!void {
        if (c.sqlite3_bind_int64(self.handle, index, value) != c.SQLITE_OK) return error.DbExecFailed;
    }

    pub fn bindDouble(self: *Stmt, index: c_int, value: f64) Error!void {
        if (c.sqlite3_bind_double(self.handle, index, value) != c.SQLITE_OK) return error.DbExecFailed;
    }

    pub fn bindBool(self: *Stmt, index: c_int, value: bool) Error!void {
        if (c.sqlite3_bind_int64(self.handle, index, if (value) 1 else 0) != c.SQLITE_OK) return error.DbExecFailed;
    }

    pub fn bindText(self: *Stmt, index: c_int, value: []const u8) Error!void {
        if (c.sqlite3_bind_text(self.handle, index, value.ptr, @intCast(value.len), c.SQLITE_TRANSIENT) != c.SQLITE_OK)
            return error.DbExecFailed;
    }

    pub fn bindOptionalInt(self: *Stmt, index: c_int, value: ?i64) Error!void {
        if (value) |v| return self.bindInt(index, v);
        return self.bindNull(index);
    }

    pub fn bindOptionalText(self: *Stmt, index: c_int, value: ?[]const u8) Error!void {
        if (value) |v| return self.bindText(index, v);
        return self.bindNull(index);
    }

    /// 绑定 BLOB 参数；SQLite 会复制（SQLITE_TRANSIENT），调用方可以释放原切片。
    pub fn bindBlob(self: *Stmt, index: c_int, value: []const u8) Error!void {
        if (c.sqlite3_bind_blob(self.handle, index, value.ptr, @intCast(value.len), c.SQLITE_TRANSIENT) != c.SQLITE_OK)
            return error.DbExecFailed;
    }

    /// 按 comptime 元组依次绑定 1..args.len 号参数。
    /// 支持：null、整数、浮点、bool、文本、可选文本/可选数值。
    /// 绑定失败一律 DbPrepareFailed（服务端既有语义）；调用方用
    /// `Conn.changes`/step 结果判断影响行数。
    pub fn bindArgs(self: *Stmt, args: anytype) Error!void {
        comptime var idx: c_int = 0;
        inline for (args) |p| {
            idx += 1;
            const rc = switch (@TypeOf(p)) {
                @TypeOf(null), @TypeOf(undefined) => c.sqlite3_bind_null(self.handle, idx),
                i64, i32, i16 => c.sqlite3_bind_int64(self.handle, idx, p),
                f64, f32 => c.sqlite3_bind_double(self.handle, idx, p),
                bool => c.sqlite3_bind_int64(self.handle, idx, if (p) 1 else 0),
                else => if (comptime isStringLike(@TypeOf(p))) blk: {
                    const s: []const u8 = p;
                    break :blk c.sqlite3_bind_text(self.handle, idx, s.ptr, @intCast(s.len), c.SQLITE_TRANSIENT);
                } else if (comptime isOptStringLike(@TypeOf(p))) blk: {
                    if (p) |sv| {
                        break :blk c.sqlite3_bind_text(self.handle, idx, sv.ptr, @intCast(sv.len), c.SQLITE_TRANSIENT);
                    }
                    break :blk c.sqlite3_bind_null(self.handle, idx);
                } else if (comptime isOptNumericLike(@TypeOf(p))) blk: {
                    if (p) |num| {
                        // 可选浮点必须绑成 double，不能走整型的 @intCast；
                        // 商品价格行的 input_per_m 等列就是可空 REAL。
                        break :blk switch (@TypeOf(num)) {
                            bool => c.sqlite3_bind_int64(self.handle, idx, if (num) 1 else 0),
                            f64, f32 => c.sqlite3_bind_double(self.handle, idx, @floatCast(num)),
                            else => c.sqlite3_bind_int64(self.handle, idx, @intCast(num)),
                        };
                    }
                    break :blk c.sqlite3_bind_null(self.handle, idx);
                } else @compileError("unsupported bind type " ++ @typeName(@TypeOf(p))),
            };
            if (rc != c.SQLITE_OK) return error.DbPrepareFailed;
        }
    }

    /// 复用同一条 INSERT：清掉上一轮的执行状态；绑定参数会全部重设。
    pub fn reset(self: *Stmt) Error!void {
        if (c.sqlite3_reset(self.handle) != c.SQLITE_OK) return error.DbExecFailed;
    }

    /// 返回 true 表示有一行，false 表示 SQLITE_DONE。
    pub fn step(self: *Stmt) Error!bool {
        const rc = c.sqlite3_step(self.handle);
        return switch (rc) {
            c.SQLITE_ROW => true,
            c.SQLITE_DONE => false,
            else => mapStepError(rc),
        };
    }

    /// step 一次并只接受 DONE/ROW（服务端 exec 用）；其余 rc 报
    /// DbExecFailed 并打印 errmsg——与改动前的失败路径一致。
    pub fn stepDone(self: *Stmt) Error!void {
        const rc = c.sqlite3_step(self.handle);
        if (rc != c.SQLITE_DONE and rc != c.SQLITE_ROW) {
            std.debug.print("sqlite exec failed: {s}\n", .{self.conn.errmsg()});
            return error.DbExecFailed;
        }
    }

    /// 列的运行时类型；服务端把列复制成 db.Value 时用。
    pub fn columnKind(self: *Stmt, index: c_int) enum { integer, float, text, null_value, other } {
        return switch (c.sqlite3_column_type(self.handle, index)) {
            c.SQLITE_INTEGER => .integer,
            c.SQLITE_FLOAT => .float,
            c.SQLITE_TEXT => .text,
            c.SQLITE_NULL => .null_value,
            else => .other,
        };
    }

    /// step 直到 SQLITE_DONE；返回是否遇到错误（消费剩余行）。
    pub fn drain(self: *Stmt) Error!void {
        while (try self.step()) {}
    }

    pub fn columnCount(self: *Stmt) usize {
        return @intCast(c.sqlite3_column_count(self.handle));
    }

    pub fn columnName(self: *Stmt, index: usize) []const u8 {
        return std.mem.span(c.sqlite3_column_name(self.handle, @intCast(index)));
    }

    pub fn columnIsNull(self: *Stmt, index: c_int) bool {
        return c.sqlite3_column_type(self.handle, index) == c.SQLITE_NULL;
    }

    pub fn columnInt(self: *Stmt, index: c_int) i64 {
        return c.sqlite3_column_int64(self.handle, index);
    }

    pub fn columnDouble(self: *Stmt, index: c_int) f64 {
        return c.sqlite3_column_double(self.handle, index);
    }

    pub fn columnText(self: *Stmt, allocator: std.mem.Allocator, index: c_int) (Error || std.mem.Allocator.Error)![]u8 {
        if (self.columnIsNull(index)) return error.DbExecFailed;
        const ptr = c.sqlite3_column_text(self.handle, index);
        const len: usize = @intCast(c.sqlite3_column_bytes(self.handle, index));
        return allocator.dupe(u8, ptr[0..len]);
    }

    pub fn columnOptionalText(self: *Stmt, allocator: std.mem.Allocator, index: c_int) (Error || std.mem.Allocator.Error)!?[]u8 {
        if (self.columnIsNull(index)) return null;
        return try self.columnText(allocator, index);
    }

    /// 读取 BLOB 列；调用方负责释放。
    pub fn columnBlob(self: *Stmt, allocator: std.mem.Allocator, index: c_int) (Error || std.mem.Allocator.Error)![]u8 {
        if (self.columnIsNull(index)) return error.DbExecFailed;
        const ptr = c.sqlite3_column_blob(self.handle, index);
        const len: usize = @intCast(c.sqlite3_column_bytes(self.handle, index));
        return allocator.dupe(u8, @as([*]const u8, @ptrCast(ptr))[0..len]);
    }
};

/// 对 ?[]const u8 / *const [N:0]u8 为真——可作 SQL 文本绑定的字符串类型。
pub fn isStringLike(comptime T: type) bool {
    if (T == []const u8) return true;
    const ti = @typeInfo(T);
    if (ti == .pointer) {
        const ptr = ti.pointer;
        if (ptr.size == .one and @typeInfo(ptr.child) == .array) return true;
        if (ptr.size == .slice and ptr.child == u8) return true;
    }
    return false;
}

/// 对 ?[]const u8 / ?*const [N:0]u8 为真——可选文本为空时绑定 NULL。
pub fn isOptStringLike(comptime T: type) bool {
    const ti = @typeInfo(T);
    if (ti != .optional) return false;
    return isStringLike(ti.optional.child);
}

/// 对可选数值/bool 类型为真——为空时绑定 NULL。
pub fn isOptNumericLike(comptime T: type) bool {
    const ti = @typeInfo(T);
    if (ti != .optional) return false;
    return switch (ti.optional.child) {
        i64, i32, i16, f64, f32, bool => true,
        else => false,
    };
}

// ---- 共享驱动行为回归（服务端引擎与 Harness 共用同一实现）----

test "事务回滚：BEGIN 后写入再 ROLLBACK 不留下行" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var conn = try Conn.open(a, ":memory:", .{});
    defer conn.close();

    try conn.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT NOT NULL)");
    try conn.exec("BEGIN IMMEDIATE");
    var insert = try conn.prepare("INSERT INTO t (id, v) VALUES (?1, ?2)");
    defer insert.deinit();
    try insert.bindInt(1, 1);
    try insert.bindText(2, "x");
    try std.testing.expect(!try insert.step());
    try conn.exec("ROLLBACK");

    var count = try conn.prepare("SELECT COUNT(*) FROM t");
    defer count.deinit();
    try std.testing.expect(try count.step());
    try std.testing.expectEqual(@as(i64, 0), count.columnInt(0));
}

test "exec 多语句：一次调用按顺序执行全部语句" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var conn = try Conn.open(a, ":memory:", .{});
    defer conn.close();

    // 旧 sqlite3_exec 语义：分号分隔的多条语句一次执行完。
    try conn.exec(
        \\CREATE TABLE multi (id INTEGER PRIMARY KEY, v TEXT NOT NULL);
        \\INSERT INTO multi (id, v) VALUES (1, 'a');
        \\INSERT INTO multi (id, v) VALUES (2, 'b');
    );
    var count = try conn.prepare("SELECT COUNT(*) FROM multi");
    defer count.deinit();
    try std.testing.expect(try count.step());
    try std.testing.expectEqual(@as(i64, 2), count.columnInt(0));
}

test "可选绑定：null 与有值都正确落库" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var conn = try Conn.open(a, ":memory:", .{});
    defer conn.close();

    try conn.exec("CREATE TABLE opt (id INTEGER PRIMARY KEY, t TEXT, n INTEGER)");
    var insert = try conn.prepare("INSERT INTO opt (id, t, n) VALUES (?1, ?2, ?3)");
    defer insert.deinit();
    try insert.bindInt(1, 1);
    try insert.bindOptionalText(2, null);
    try insert.bindOptionalInt(3, null);
    try std.testing.expect(!try insert.step());
    try insert.reset();
    try insert.bindInt(1, 2);
    try insert.bindOptionalText(2, "v");
    try insert.bindOptionalInt(3, 42);
    try std.testing.expect(!try insert.step());

    var select = try conn.prepare("SELECT id, t, n FROM opt ORDER BY id");
    defer select.deinit();
    try std.testing.expect(try select.step());
    try std.testing.expect(select.columnIsNull(1));
    try std.testing.expect(select.columnIsNull(2));
    try std.testing.expect(try select.step());
    try std.testing.expectEqualStrings("v", try select.columnText(a, 1));
    try std.testing.expectEqual(@as(i64, 42), select.columnInt(2));
    try std.testing.expect(!try select.step());
}

test "语句生命周期：reset 复用与 finalize 后可重开新语句" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var conn = try Conn.open(a, ":memory:", .{});
    defer conn.close();

    try conn.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT NOT NULL)");
    var insert = try conn.prepare("INSERT INTO t (id, v) VALUES (?1, ?2)");
    for (0..3) |i| {
        try insert.reset();
        try insert.bindInt(1, @intCast(i));
        try insert.bindText(2, "row");
        try std.testing.expect(!try insert.step());
    }
    insert.deinit();

    // finalize 之后再 prepare 同一语句仍可执行（驱动不持有语句状态）。
    var again = try conn.prepare("INSERT INTO t (id, v) VALUES (?1, ?2)");
    defer again.deinit();
    try again.bindInt(1, 99);
    try again.bindText(2, "after");
    try std.testing.expect(!try again.step());

    var count = try conn.prepare("SELECT COUNT(*) FROM t");
    defer count.deinit();
    try std.testing.expect(try count.step());
    try std.testing.expectEqual(@as(i64, 4), count.columnInt(0));
}

test "重开：同一文件重新打开后数据与 user_version 仍在" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const path = try std.fs.path.resolve(std.testing.allocator, &.{ std.testing.TmpDir.parent_dir_path, tmp.sub_path[0..], "reopen.db" });
    defer std.testing.allocator.free(path);

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    {
        var conn = try Conn.open(a, path, .{ .busy_timeout_ms = 5_000, .synchronous_full = true });
        defer conn.close();
        try conn.exec("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT NOT NULL)");
        try conn.exec("INSERT INTO t (id, v) VALUES (1, 'persisted')");
        try conn.setUserVersion(a, 3);
    }
    {
        var conn = try Conn.open(a, path, .{ .busy_timeout_ms = 5_000, .synchronous_full = true });
        defer conn.close();
        try std.testing.expectEqual(@as(i64, 3), try conn.userVersion(a));
        var select = try conn.prepare("SELECT v FROM t WHERE id = 1");
        defer select.deinit();
        try std.testing.expect(try select.step());
        try std.testing.expectEqualStrings("persisted", try select.columnText(a, 0));
    }
}
