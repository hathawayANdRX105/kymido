const std = @import("std");

/// Patch 保留 JSON 字段“省略”和“显式 null”的区别。std.json 解析后
/// 普通的 ?T 做不到这一点，导致可空更新（上下文窗口、渠道测试模型）失真。
pub fn Patch(comptime T: type) type {
    return struct {
        inner: union(enum) { missing, set: T, clear } = .missing,

        pub fn set(value: T) @This() {
            return .{ .inner = .{ .set = value } };
        }
        pub fn clear() @This() {
            return .{ .inner = .clear };
        }
        pub fn isSet(self: @This()) bool {
            return self.inner == .set;
        }
        pub fn resolve(self: @This(), current: T) T {
            return switch (self.inner) {
                .set => |value| value,
                .missing, .clear => current,
            };
        }
        pub fn resolveNullable(self: @This(), current: ?T) ?T {
            return switch (self.inner) {
                .set => |value| value,
                .clear => null,
                .missing => current,
            };
        }

        pub fn jsonParse(allocator: std.mem.Allocator, source: anytype, options: std.json.ParseOptions) !@This() {
            if (try source.peekNextTokenType() == .null) {
                _ = try source.next();
                return clear();
            }
            return set(try std.json.innerParse(T, allocator, source, options));
        }
        pub fn jsonParseFromValue(allocator: std.mem.Allocator, source: std.json.Value, options: std.json.ParseOptions) !@This() {
            if (source == .null) return clear();
            return set(try std.json.innerParseFromValue(T, allocator, source, options));
        }
    };
}

test "Patch 区分省略、设置和显式 null" {
    const omitted = try std.json.parseFromSliceLeaky(struct { value: Patch([]const u8) = .{} }, std.testing.allocator, "{}", .{});
    try std.testing.expect(omitted.value.inner == .missing);
    const parsed = try std.json.parseFromSliceLeaky(struct { value: Patch([]const u8) = .{} }, std.testing.allocator, "{\"value\":null}", .{});
    try std.testing.expect(parsed.value.inner == .clear);
    const set = try std.json.parseFromSliceLeaky(struct { value: Patch([]const u8) = .{} }, std.testing.allocator, "{\"value\":\"x\"}", .{});
    try std.testing.expectEqualStrings("x", set.value.resolveNullable("old").?);
    try std.testing.expect(parsed.value.resolveNullable("old") == null);
}
