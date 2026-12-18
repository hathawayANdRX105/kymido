//! Reply 包的独立测试引导：应用 User 全部账本 + Reply 自己的 relay 账本。
//!
//! Reply 测试直接 INSERT auth_users / token 种子行，因此前置是
//! User.apply（auth + user 账本）再 reply.apply（relay 账本）。
//! 计费表属于 packages/billing，不在这里应用。

const std = @import("std");
const user = @import("user");
const reply = @import("reply");
const db_runtime = @import("db_runtime");

pub fn open(allocator: std.mem.Allocator, io: std.Io, target: []const u8) !db_runtime.Runtime {
    var runtime = db_runtime.Runtime.open(allocator, io, target) catch |e| {
        // :memory: 只属于 SQLite；PostgreSQL 形态下 SQLite 用例跳过
        // （与原 tests/bootstrap.zig 相同语义）。
        if (std.mem.eql(u8, target, ":memory:")) return error.SkipZigTest;
        return e;
    };
    errdefer runtime.close();
    var leased = try runtime.acquireRequest();
    defer leased.releaseRequest();
    try user.apply(allocator, &leased.conn.?);
    try reply.apply(allocator, &leased.conn.?);
    return runtime;
}
