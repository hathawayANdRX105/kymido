//! 字符串工具：切片上的成员判断。
//! 只依赖 std。
const std = @import("std");

/// 线性查找：value 等于列表任一项时返回 true。
pub fn contains(list: []const []const u8, value: []const u8) bool {
    for (list) |item| if (std.mem.eql(u8, item, value)) return true;
    return false;
}
