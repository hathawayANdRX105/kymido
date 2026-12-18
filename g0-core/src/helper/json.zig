//! JSON 值工具：编解码、字符串数组与递归对象合并。
//! 只依赖 std；JSON 以文本或 std.json.Value 返回，保持引擎无关。
const std = @import("std");

/// 解析 JSON 文本，结果由传入的分配器持有。
pub fn parseJson(a: std.mem.Allocator, text: []const u8) !std.json.Value {
    return std.json.parseFromSliceLeaky(std.json.Value, a, text, .{});
}

/// 把 JSON 值编码成文本。
pub fn jsonText(a: std.mem.Allocator, value: std.json.Value) ![]const u8 {
    return std.json.Stringify.valueAlloc(a, value, .{});
}

/// 把 JSON 数组里的元素逐一读成字符串；非字符串元素报错。
pub fn stringArrayValue(a: std.mem.Allocator, value: std.json.Value) ![]const []const u8 {
    const array = switch (value) {
        .array => |items| items,
        else => return error.InvalidJsonArray,
    };
    const out = try a.alloc([]const u8, array.items.len);
    for (array.items, out) |item, *s| {
        s.* = switch (item) {
            .string => |text| text,
            else => return error.InvalidJsonArray,
        };
    }
    return out;
}

/// 解析 JSON 字符串数组文本。
pub fn stringArray(a: std.mem.Allocator, text: []const u8) ![]const []const u8 {
    return stringArrayValue(a, try parseJson(a, text));
}

/// 递归合并两个 JSON 对象：patch 覆盖 base 的同名键，嵌套对象逐层合并。
pub fn mergeObjects(a: std.mem.Allocator, base: std.json.Value, patch: std.json.Value) !std.json.Value {
    const base_object = switch (base) {
        .object => |object| object,
        else => return error.InvalidSettingsJson,
    };
    const patch_object = switch (patch) {
        .object => |object| object,
        else => return error.InvalidSettingsJson,
    };
    var merged: std.json.ObjectMap = .empty;
    var base_it = base_object.iterator();
    while (base_it.next()) |entry| try merged.put(a, entry.key_ptr.*, entry.value_ptr.*);
    var patch_it = patch_object.iterator();
    while (patch_it.next()) |entry| {
        const value = if (merged.get(entry.key_ptr.*)) |old| switch (old) {
            .object => if (entry.value_ptr.* == .object) try mergeObjects(a, old, entry.value_ptr.*) else entry.value_ptr.*,
            else => entry.value_ptr.*,
        } else entry.value_ptr.*;
        try merged.put(a, entry.key_ptr.*, value);
    }
    return .{ .object = merged };
}

test "时间戳校验拒绝有损存储且合并保留同级键" {
    const format = @import("time.zig");
    try std.testing.expect(format.validTimestamp("2026-11-27T12:30:00Z"));
    try std.testing.expect(!format.validTimestamp("2026-11-27"));
    try std.testing.expect(!format.validTimestamp("2026-13-27T12:30:00Z"));

    // 跨年加秒与解析互为逆运算，grant 的 duration 过期依赖它。
    const rounded = try format.addSeconds(std.testing.allocator, "2026-12-31T23:59:59Z", 1);
    defer std.testing.allocator.free(rounded);
    try std.testing.expectEqualStrings("2027-01-01T00:00:00Z", rounded);
    try std.testing.expectEqual(@as(i64, 1767225600), try format.parseTimestamp("2026-01-01T00:00:00Z"));
    try std.testing.expectError(error.InvalidTimestamp, format.parseTimestamp("2026-02-30T00:00:00Z"));

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    const base = try parseJson(a, "{\"theme\":\"dark\",\"nested\":{\"a\":1,\"b\":2}}");
    const patch = try parseJson(a, "{\"nested\":{\"a\":3},\"extra\":true}");
    const merged = try mergeObjects(a, base, patch);
    const nested = merged.object.get("nested").?.object;
    try std.testing.expectEqual(@as(i64, 3), nested.get("a").?.integer);
    try std.testing.expectEqual(@as(i64, 2), nested.get("b").?.integer);
    try std.testing.expect(merged.object.get("extra").?.bool);
    try std.testing.expectEqualStrings("dark", merged.object.get("theme").?.string);
}
