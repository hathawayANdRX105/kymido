//! 把原生 Harness 事件投影成冻结的 NDJSON 契约。
//!
//! 输出形状声明在 core dto 的 Harness 家族里，事件编码与历史视图共用；
//! 这里只做映射与编码，不携带 Harness 运行时策略。
const std = @import("std");
const dto = @import("dto.zig");
const harness_runtime = @import("harness_runtime");

pub fn encode(allocator: std.mem.Allocator, value: dto.HarnessStreamEvent) ![]u8 {
    var writer: std.Io.Writer.Allocating = .init(allocator);
    errdefer writer.deinit();
    var json: std.json.Stringify = .{ .writer = &writer.writer };
    try json.beginObject();
    try json.objectField("type");
    try json.write(@tagName(std.meta.activeTag(value)));
    switch (value) {
        inline else => |payload| {
            inline for (@typeInfo(@TypeOf(payload)).@"struct".field_names) |name| {
                try json.objectField(name);
                try json.write(@field(payload, name));
            }
        },
    }
    try json.endObject();
    try writer.writer.writeByte('\n');
    return writer.toOwnedSlice();
}

/// 工具名 -> 展示类别。complete_task 有固定类别 `completion`（客户端据此用
/// 完成图标）；真实名字始终保留在事件与历史的 name 字段里。
pub fn toolKind(name: []const u8) []const u8 {
    if (std.mem.eql(u8, name, harness_runtime.complete_task_name)) return "completion";
    if (std.mem.eql(u8, name, "read")) return "read";
    if (std.mem.eql(u8, name, "grep")) return "search";
    if (std.mem.eql(u8, name, "write")) return "edit";
    if (std.mem.eql(u8, name, "bash")) return "execute";
    return "other";
}

pub fn previewArg(arguments: []const u8) []const u8 {
    return arguments[0..@min(arguments.len, 120)];
}

/// StopReason -> NDJSON wire 词。done 帧与历史 turn_end 共用同一套词汇。
pub fn stopWire(reason: harness_runtime.StopReason) []const u8 {
    return switch (reason) {
        .completed => "end_turn",
        .cancelled => "cancelled",
        .max_iters => "max_turn_requests",
        .final_missing => "final_missing",
        .failed => "failed",
    };
}

/// failed 之外的终态没有附带文案。
pub fn stopError(reason: harness_runtime.StopReason) ?[]const u8 {
    return switch (reason) {
        .failed => |text| text,
        else => null,
    };
}

/// core dto Harness 家族里的声明形状：视图投影直接使用，不再另立第二套。
pub const SessionRow = dto.HarnessSessionRow;
pub const WorkspaceRow = dto.HarnessWorkspaceRow;
pub const HistoryMessage = dto.HarnessHistoryMessageView;

test "工具类别是展示映射，真实名字保持独立" {
    try std.testing.expectEqualStrings("completion", toolKind("complete_task"));
    try std.testing.expectEqualStrings("read", toolKind("read"));
    try std.testing.expectEqualStrings("search", toolKind("grep"));
    try std.testing.expectEqualStrings("edit", toolKind("write"));
    try std.testing.expectEqualStrings("execute", toolKind("bash"));
    try std.testing.expectEqualStrings("other", toolKind("frobnicate"));
}

test "stopWire 区分 final_missing 与 failed" {
    try std.testing.expectEqualStrings("final_missing", stopWire(.final_missing));
    try std.testing.expectEqualStrings("failed", stopWire(.{ .failed = "boom" }));
    try std.testing.expectEqualStrings("end_turn", stopWire(.completed));
    try std.testing.expectEqualStrings("boom", stopError(.{ .failed = "boom" }).?);
    try std.testing.expect(stopError(.completed) == null);
}

test "事件帧编码携带尝试 id 与真实工具名" {
    const allocator = std.testing.allocator;
    const line = try encode(allocator, .{ .tool_start = .{
        .id = "call-1",
        .name = "complete_task",
        .kind = toolKind("complete_task"),
        .title = "complete_task",
        .input = "{}",
    } });
    defer allocator.free(line);
    try std.testing.expect(std.mem.indexOf(u8, line, "\"name\":\"complete_task\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, line, "\"kind\":\"completion\"") != null);

    const final_line = try encode(allocator, .{ .final = .{ .text = "report", .attempt_id = 2 } });
    defer allocator.free(final_line);
    try std.testing.expect(std.mem.indexOf(u8, final_line, "\"type\":\"final\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, final_line, "\"attempt_id\":2") != null);

    const done_line = try encode(allocator, .{ .done = .{ .stop_reason = "final_missing" } });
    defer allocator.free(done_line);
    try std.testing.expect(std.mem.indexOf(u8, done_line, "\"type\":\"done\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, done_line, "\"stop_reason\":\"final_missing\"") != null);
}
