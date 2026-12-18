//! API 进程的数据库运行时。
//!
//! 编译进二进制的数据库引擎拥有连接池。每个请求借用一个短期租约，
//! 使多语句事务停留在同一条物理连接上。认证密钥属于 `config`，
//! 不进入存储层。

const std = @import("std");
const db = @import("db");

pub const Runtime = struct {
    pool: *db.engine.Pool,
    allocator: std.mem.Allocator,
    /// 仅在 `acquireRequest` 返回的租借副本上设置。进程级运行时
    /// 没有此字段，直接调用方使用短期租约。
    conn: ?db.engine.Conn = null,
    io: std.Io,

    /// Opens only the engine pool. The application applies its selected schema before serving.
    pub fn open(a: std.mem.Allocator, io: std.Io, target: []const u8) !Runtime {
        const pool = try a.create(db.engine.Pool);
        errdefer a.destroy(pool);
        pool.* = try db.engine.Pool.init(a, io, target);
        errdefer pool.deinit();

        return .{ .pool = pool, .allocator = a, .io = io };
    }

    /// 开启事务。**必须在请求租约上调用**：进程级运行时的
    /// `query`/`exec` 每次都会重新借一条连接，`BEGIN` 与 `COMMIT` 可能
    /// 落在不同物理连接上（pg 池有 3 条），事务会被静默丢弃。
    pub fn beginTransaction(self: *Runtime) !void {
        if (self.conn == null) return error.LeaseRequired;
        _ = try self.exec("BEGIN", .{});
    }

    pub fn commitTransaction(self: *Runtime) !void {
        if (self.conn == null) return error.LeaseRequired;
        _ = try self.exec("COMMIT", .{});
    }

    pub fn rollbackTransaction(self: *Runtime) void {
        const conn = self.conn orelse return;
        var leased = conn;
        leased.rollback() catch {};
    }
    /// 为一个请求借入连接。返回的运行时是栈副本，其 `conn`
    /// 属于此租约；返回前必须释放。
    pub fn acquireRequest(self: *Runtime) !Runtime {
        return .{
            .pool = self.pool,
            .allocator = self.allocator,
            .conn = try self.pool.acquire(),
            .io = self.io,
        };
    }

    pub fn releaseRequest(self: *Runtime) void {
        if (self.conn) |conn| self.pool.release(conn);
        self.conn = null;
    }

    /// 调用方必须先停止请求线程：`deinit` 会释放尚未归还的
    /// 租约仍可能引用的连接池内存。
    pub fn close(self: *Runtime) void {
        self.pool.deinit();
        self.allocator.destroy(self.pool);
    }

    /// 执行查询，并把返回行复制到 `a`。
    pub fn query(self: *Runtime, a: std.mem.Allocator, sql: []const u8, args: anytype) ![]db.Row {
        if (self.conn) |conn| {
            var leased = conn;
            return leased.query(a, sql, args);
        }
        var short = self.pool.acquire() catch return error.DbOpenFailed;
        defer self.pool.release(short);
        return short.query(a, sql, args);
    }

    pub fn exec(self: *Runtime, sql: []const u8, args: anytype) !u64 {
        if (self.conn) |conn| {
            var leased = conn;
            return leased.exec(sql, args);
        }
        var short = self.pool.acquire() catch return error.DbOpenFailed;
        defer self.pool.release(short);
        return short.exec(sql, args);
    }
};
