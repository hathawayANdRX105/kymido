//! presets 包的独立测试引导：只打开自己的账本。

const std = @import("std");
const presets = @import("presets");
const db_runtime = @import("db_runtime");

pub fn open(allocator: std.mem.Allocator, io: std.Io, target: []const u8) !db_runtime.Runtime {
    var runtime = db_runtime.Runtime.open(allocator, io, target) catch |e| {
        // :memory: 只属于 SQLite。
        if (std.mem.eql(u8, target, ":memory:")) return error.SkipZigTest;
        return e;
    };
    errdefer runtime.close();
    var leased = try runtime.acquireRequest();
    defer leased.releaseRequest();
    try presets.apply(allocator, &leased.conn.?);
    return runtime;
}
