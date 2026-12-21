//! read 输出与 write 输入共用的物理行坐标。

const std = @import("std");
const utils = @import("../utils.zig");

pub const RangeError = error{ InvalidArguments, InvalidRange, RangeOutOfBounds };
/// 起点从 1 开始，数量为 0 时表示写入前的插入位置。
pub const Range = struct { offset: usize, limit: usize };
/// 行正文不含 CRLF 或 LF，end 则包含行尾，便于保留未修改的原始字节。
pub const Line = struct { start: usize, content_end: usize, end: usize };
/// 区间两端都是原始字节偏移，end 不包含。
pub const Span = struct { start: usize, end: usize, offset: usize, limit: usize };
/// read 可在 EOF 收尾，write 必须覆盖完整声明区间。
pub const Selection = enum { read, write };

/// 按物理行遍历，末尾终止符不会产生额外空行。
pub const Lines = struct {
    contents: []const u8,
    offset: usize,

    pub fn init(contents: []const u8) Lines {
        return .{ .contents = contents, .offset = 0 };
    }

    pub fn next(self: *Lines) ?Line {
        if (self.offset == self.contents.len) return null;

        const start = self.offset;
        const newline = std.mem.indexOfScalarPos(u8, self.contents, start, '\n');
        const end = if (newline) |position| position + 1 else self.contents.len;
        var content_end = newline orelse end;

        if (newline != null and content_end > start and self.contents[content_end - 1] == '\r') {
            content_end -= 1;
        }
        self.offset = end;
        return .{ .start = start, .content_end = content_end, .end = end };
    }
};

/// 省略范围表示全文，只传起点表示一行，数量不能独立出现。
pub fn parse(args: utils.Args) RangeError!?Range {
    const object = args.parsed.value.object;
    const start_value = object.get("offset");
    const count_value = object.get("limit");

    if (start_value == null) {
        if (count_value != null) return error.InvalidRange;
        return null;
    }

    const start = switch (start_value.?) {
        .integer => |number| number,
        else => return error.InvalidRange,
    };
    const limit_value = if (count_value) |value| switch (value) {
        .integer => |number| number,
        else => return error.InvalidRange,
    } else 1;

    if (start < 1 or limit_value < 0) return error.InvalidRange;
    return .{
        .offset = std.math.cast(usize, start) orelse return error.InvalidRange,
        .limit = std.math.cast(usize, limit_value) orelse return error.InvalidRange,
    };
}

/// 空文件为 0 行，非空末行即使没有终止符也算一行。
pub fn count(contents: []const u8) usize {
    if (contents.len == 0) return 0;
    return std.mem.count(u8, contents, "\n") + @intFromBool(contents[contents.len - 1] != '\n');
}

/// 读取范围在 EOF 收尾，写入范围必须完整落在文件内。
pub fn selectedCount(requested: Range, total_lines: usize, selection: Selection) RangeError!usize {
    if (requested.offset == 0) return error.InvalidRange;
    const skipped = requested.offset - 1;

    if (skipped > total_lines) return error.RangeOutOfBounds;
    if (selection == .read and requested.limit == 0) return error.InvalidRange;
    if (requested.limit != 0 and skipped == total_lines) return error.RangeOutOfBounds;
    if (selection == .write and requested.limit > total_lines - skipped) {
        return error.RangeOutOfBounds;
    }

    return @min(requested.limit, total_lines - skipped);
}

/// 将行区间换算为原始字节区间，拒绝写越界及无效插入位置。
pub fn select(contents: []const u8, range: ?Range, selection: Selection) RangeError!Span {
    const total = count(contents);
    const requested = range orelse return .{
        .start = 0,
        .end = contents.len,
        .offset = if (total == 0) 0 else 1,
        .limit = total,
    };

    const selected_count = try selectedCount(requested, total, selection);
    const skipped = requested.offset - 1;
    var lines = Lines.init(contents);
    for (0..skipped) |_| _ = lines.next();
    const start = lines.offset;
    for (0..selected_count) |_| _ = lines.next();

    return .{
        .start = start,
        .end = lines.offset,
        .offset = requested.offset,
        .limit = selected_count,
    };
}

test "行范围：原始行尾和行坐标保持一致" {
    try std.testing.expectEqual(0, count(""));
    try std.testing.expectEqual(2, count("甲\r\n乙\r\n"));
    try std.testing.expectEqual(2, count("甲\n乙"));
    try std.testing.expectEqual(1, count("\n"));

    try std.testing.expectEqual(1, try selectedCount(.{ .offset = 2, .limit = std.math.maxInt(usize) }, 2, .read));
    try std.testing.expectEqual(0, try selectedCount(.{ .offset = 3, .limit = 0 }, 2, .write));
    try std.testing.expectError(error.RangeOutOfBounds, selectedCount(.{ .offset = 2, .limit = 2 }, 2, .write));

    const span = try select("甲\r\n乙\r\n丙", .{ .offset = 2, .limit = 1 }, .write);
    try std.testing.expectEqualStrings("乙\r\n", "甲\r\n乙\r\n丙"[span.start..span.end]);
    const tail = try select("甲\n乙", .{ .offset = 2, .limit = std.math.maxInt(usize) }, .read);
    try std.testing.expectEqual(1, tail.limit);
    try std.testing.expectError(error.RangeOutOfBounds, select("甲\n乙", .{ .offset = 2, .limit = 2 }, .write));
    try std.testing.expectError(error.RangeOutOfBounds, select("", .{ .offset = 1, .limit = 1 }, .read));
}
