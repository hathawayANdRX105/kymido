//! 业务测试显式使用的产品 schema：引擎测试直接打开 Runtime。
const std = @import("std");
const Runtime = @import("db_runtime").Runtime;

pub fn open(allocator: std.mem.Allocator, io: std.Io, target: []const u8) !Runtime {
    // :memory: 是 SQLite 支持的正常目标；打开失败必须让测试失败，不能静默 skip。
    var runtime = try Runtime.open(allocator, io, target);
    errdefer runtime.close();
    try @import("server_schema").apply(allocator, &runtime);
    return runtime;
}
