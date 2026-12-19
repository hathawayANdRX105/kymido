//! 数据库行投影辅助：把可空列读成 `?T`。
//! 只依赖 db 的行契约，不承载业务规则。
const db = @import("db");

/// 列不存在或为 NULL 时返回 null；其他类型报错。
pub fn nullableText(row: db.Row, name: []const u8) !?[]const u8 {
    const value = row.get(name) orelse return null;
    return switch (value) {
        .null => null,
        .text => |text| text,
        else => error.WrongType,
    };
}

/// 列不存在或为 NULL 时返回 null；REAL 按整数读取。
pub fn nullableInt(row: db.Row, name: []const u8) !?i64 {
    const value = row.get(name) orelse return null;
    return switch (value) {
        .null => null,
        .int => |n| n,
        .real => |n| @intFromFloat(n),
        else => error.WrongType,
    };
}
