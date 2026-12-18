//! 业务测试显式使用的产品 schema：引擎测试直接打开 Runtime。
const std = @import("std");
const Runtime = @import("db_runtime").Runtime;

pub fn open(allocator: std.mem.Allocator, io: std.Io, target: []const u8) !Runtime {
    var runtime = Runtime.open(allocator, io, target) catch |e| {
        // :memory: 只属于 SQLite；PostgreSQL 用例须显式传入 KYMIDO_TEST_DATABASE_URL 的库。
        if (std.mem.eql(u8, target, ":memory:")) return error.SkipZigTest;
        return e;
    };
    errdefer runtime.close();
    try @import("server_schema").apply(allocator, &runtime);
    return runtime;
}
