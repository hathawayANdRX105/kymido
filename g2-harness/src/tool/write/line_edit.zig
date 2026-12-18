//! write 的小文件行区间替换与换行状态保留。

const std = @import("std");
const file_version = @import("../read/file_version.zig");
const line_range = @import("../read/line_range.zig");

fn newlineNear(contents: []const u8, offset: usize) []const u8 {
    const newline = std.mem.indexOfScalarPos(u8, contents, offset, '\n') orelse
        std.mem.lastIndexOfScalar(u8, contents[0..offset], '\n') orelse return "\n";
    return if (newline > 0 and contents[newline - 1] == '\r') "\r\n" else "\n";
}

fn appendBounded(allocator: std.mem.Allocator, output: *std.ArrayList(u8), text: []const u8) (std.mem.Allocator.Error || error{FileTooLarge})!void {
    const output_len: u64 = @intCast(output.items.len);
    const text_len: u64 = @intCast(text.len);
    if (text_len > file_version.max_file_bytes - output_len) return error.FileTooLarge;
    try output.appendSlice(allocator, text);
}

/// 小文件范围改写保留区间之外的原始字节及 EOF 换行状态。
pub fn replace(
    allocator: std.mem.Allocator,
    contents: []const u8,
    range: line_range.Range,
    replacement: []const u8,
) (std.mem.Allocator.Error || line_range.RangeError || error{ FileTooLarge, InvalidText })![]u8 {
    try file_version.validateText(contents);
    try file_version.validateText(replacement);
    const span = try line_range.select(contents, range, .write);
    const newline = newlineNear(contents, span.start);
    const terminated = std.mem.endsWith(u8, contents, "\n");
    var prefix = contents[0..span.start];
    const suffix = contents[span.end..];

    if (range.line_count > 0 and replacement.len == 0 and suffix.len == 0 and !terminated) {
        if (std.mem.endsWith(u8, prefix, "\r\n")) {
            prefix = prefix[0 .. prefix.len - 2];
        } else if (std.mem.endsWith(u8, prefix, "\n")) {
            prefix = prefix[0 .. prefix.len - 1];
        }
    }

    var output: std.ArrayList(u8) = .empty;
    defer output.deinit(allocator);
    try appendBounded(allocator, &output, prefix);

    if (replacement.len != 0) {
        if (prefix.len > 0 and !std.mem.endsWith(u8, prefix, "\n")) {
            try appendBounded(allocator, &output, newline);
        }

        var lines = line_range.Lines.init(replacement);
        while (lines.next()) |line| {
            try appendBounded(allocator, &output, replacement[line.start..line.content_end]);
            if (line.end < replacement.len or suffix.len > 0 or terminated) {
                try appendBounded(allocator, &output, newline);
            }
        }
    }
    try appendBounded(allocator, &output, suffix);
    return output.toOwnedSlice(allocator);
}

const ReplacementCase = struct {
    before: []const u8,
    start: usize,
    count: usize,
    replacement: []const u8,
    after: []const u8,
};

test "小文件范围改写：插入删除保留块外字节和末行状态" {
    const cases: []const ReplacementCase = &.{
        .{ .before = "a\nb\nc\n", .start = 2, .count = 1, .replacement = "甲\n乙\n", .after = "a\n甲\n乙\nc\n" },
        .{ .before = "a\r\nb\r\nc\n", .start = 2, .count = 1, .replacement = "甲\n乙", .after = "a\r\n甲\r\n乙\r\nc\n" },
        .{ .before = "a\nb\nc", .start = 3, .count = 1, .replacement = "", .after = "a\nb" },
        .{ .before = "a\r\nb", .start = 2, .count = 1, .replacement = "", .after = "a" },
        .{ .before = "a\nb\n", .start = 2, .count = 1, .replacement = "", .after = "a\n" },
        .{ .before = "a\nb", .start = 3, .count = 0, .replacement = "c\n", .after = "a\nb\nc" },
        .{ .before = "a\nb\n", .start = 3, .count = 0, .replacement = "c", .after = "a\nb\nc\n" },
        .{ .before = "a\nb\n", .start = 1, .count = 0, .replacement = "\n", .after = "\na\nb\n" },
        .{ .before = "a\nb", .start = 2, .count = 0, .replacement = "", .after = "a\nb" },
        .{ .before = "a\nb", .start = 1, .count = 2, .replacement = "", .after = "" },
        .{ .before = "", .start = 1, .count = 0, .replacement = "甲\r\n乙\r\n", .after = "甲\n乙" },
    };

    for (cases) |case| {
        const actual = try replace(std.testing.allocator, case.before, .{ .start_line = case.start, .line_count = case.count }, case.replacement);
        defer std.testing.allocator.free(actual);
        try std.testing.expectEqualStrings(case.after, actual);
    }
}
