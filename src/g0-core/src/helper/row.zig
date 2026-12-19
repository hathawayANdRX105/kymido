//! 行投影与币种代码规范化：可空 REAL/BOOL 列与业务代码统一格式。
//! 依赖 db 的行契约，不持有连接或事务。
const std = @import("std");
const db = @import("db");
const format = @import("time.zig");

/// 列不存在或为 NULL 时返回 null；REAL/INT 都按浮点读。
pub fn nullableReal(row: db.Row, name: []const u8) !?f64 {
    return switch (row.get(name) orelse .null) {
        .null => null,
        .real => |value| value,
        .int => |value| @floatFromInt(value),
        else => error.WrongType,
    };
}

/// 列不存在或为 NULL 时返回 null；整数按布尔读。
pub fn nullableBool(row: db.Row, name: []const u8) !?bool {
    return switch (row.get(name) orelse .null) {
        .null => null,
        .int => |value| value != 0,
        else => error.WrongType,
    };
}

/// 币种/单位代码：去除首尾空白、转大写，拒绝非法格式。
pub fn normalizeCode(a: std.mem.Allocator, raw: []const u8) !?[]const u8 {
    const trimmed = std.mem.trim(u8, raw, " \t\r\n");
    const out = try a.alloc(u8, trimmed.len);
    for (trimmed, out) |ch, *dst| dst.* = std.ascii.toUpper(ch);
    if (!validCurrencyCode(out)) return null;
    return out;
}

fn validCurrencyCode(code: []const u8) bool {
    if (code.len == 0 or code.len > 16 or !std.ascii.isAlphabetic(code[0]) or !std.ascii.isUpper(code[0])) return false;
    for (code[1..]) |ch| {
        if (!std.ascii.isAlphanumeric(ch) and ch != '_') return false;
        if (ch >= 'a' and ch <= 'z') return false;
    }
    return true;
}
