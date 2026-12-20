//! OpenAI 兼容请求消息、工具 schema 与响应 JSON 解析。
const std = @import("std");
const types = @import("core").harness_types;
const Tool = types.Tool;
const Record = types.record.Record;
const Model = types.Model;
const Context = @import("harness_context");
const Json = std.json;
const Value = Json.Value;

/// 把记录历史转成 OpenAI messages。
/// 同一次 assistant 响应里的 content 与多个 tool_calls 必须合成一条消息，
/// 否则并行工具调用回放不符合协议。单独的 reasoning 记录不回传。
/// 压缩：检查点边界之前的记录不发；S1/S2 在这层改写旧工具输出（records 不动）。
pub fn appendHistory(allocator: std.mem.Allocator, messages: *Json.Array, history: []const Record, options: Context.Options) !void {
    try Context.addSummaryPrefix(allocator, messages, history);
    const plan = Context.viewPlan(history, options);
    const boundary = Context.summaryBoundary(history);

    var i: usize = 0;
    while (i < history.len) : (i += 1) {
        if (boundary) |until| {
            if (history[i].id <= until) continue;
        }
        switch (history[i].part) {
            .input => |text| try messages.append(try message(allocator, "user", text)),
            .reasoning => {},
            .assistant, .final => |text| {
                var calls: std.ArrayList(Tool.Call) = .empty;
                var j = i + 1;
                while (j < history.len) : (j += 1) {
                    switch (history[j].part) {
                        .tool_call => |call| try calls.append(allocator, call),
                        else => break,
                    }
                }
                if (text.len != 0 or calls.items.len != 0) {
                    try messages.append(try assistantMessage(allocator, text, calls.items));
                }
                i = j - 1;
            },
            .tool_call => {
                // 没有 assistant 前缀的孤立 tool_call：合并连续记录成一条消息。
                var calls: std.ArrayList(Tool.Call) = .empty;
                var j = i;
                while (j < history.len) : (j += 1) {
                    switch (history[j].part) {
                        .tool_call => |call| try calls.append(allocator, call),
                        else => break,
                    }
                }
                try messages.append(try assistantMessage(allocator, "", calls.items));
                i = j - 1;
            },
            .tool_result => |result| {
                if (try Context.viewToolResult(allocator, history, plan, i)) |rewritten| {
                    try messages.append(try toolResultMessage(allocator, .{ .call_id = result.call_id, .output = rewritten, .failed = result.failed }));
                } else {
                    try messages.append(try toolResultMessage(allocator, result));
                }
            },
            .summary => {},
            .turn_end => {},
        }
    }
}

pub fn buildTools(allocator: std.mem.Allocator, specs: []const Tool) !?Value {
    if (specs.len == 0) return null;
    var array: Json.Array = .init(allocator);
    for (specs) |spec| {
        var function_obj: Json.ObjectMap = .{};
        try function_obj.put(allocator, "name", .{ .string = spec.name });
        try function_obj.put(allocator, "description", .{ .string = spec.description });
        // 真 schema：Tool.Parameters 是单一事实源，模型才能给出正确参数。
        try function_obj.put(allocator, "parameters", try parametersSchema(allocator, spec.parameters));

        var tool_obj: Json.ObjectMap = .{};
        try tool_obj.put(allocator, "type", .{ .string = "function" });
        try tool_obj.put(allocator, "function", .{ .object = function_obj });
        try array.append(.{ .object = tool_obj });
    }
    return .{ .array = array };
}

fn parametersSchema(allocator: std.mem.Allocator, parameters: Tool.Parameters) !Value {
    var schema: Json.ObjectMap = .{};
    try schema.put(allocator, "type", .{ .string = "object" });

    var properties: Json.ObjectMap = .{};
    for (parameters.properties) |property| {
        var p: Json.ObjectMap = .{};
        try p.put(allocator, "type", .{ .string = property.kind.jsonName() });
        try p.put(allocator, "description", .{ .string = property.description });
        try properties.put(allocator, property.name, .{ .object = p });
    }
    try schema.put(allocator, "properties", .{ .object = properties });

    var required: Json.Array = .init(allocator);
    for (parameters.required) |name| try required.append(.{ .string = name });
    try schema.put(allocator, "required", .{ .array = required });

    return .{ .object = schema };
}

pub fn message(allocator: std.mem.Allocator, role: []const u8, content: []const u8) !Value {
    var obj: Json.ObjectMap = .{};
    try obj.put(allocator, "role", .{ .string = role });
    try obj.put(allocator, "content", .{ .string = content });

    return .{ .object = obj };
}

fn assistantMessage(allocator: std.mem.Allocator, text: []const u8, calls: []const Tool.Call) !Value {
    var obj: Json.ObjectMap = .{};
    try obj.put(allocator, "role", .{ .string = "assistant" });
    if (text.len != 0) {
        try obj.put(allocator, "content", .{ .string = text });
    } else {
        try obj.put(allocator, "content", .null);
    }
    if (calls.len != 0) {
        var array: Json.Array = .init(allocator);
        for (calls) |call| try array.append(try toolCallObject(allocator, call));
        try obj.put(allocator, "tool_calls", .{ .array = array });
    }
    return .{ .object = obj };
}

fn toolCallObject(allocator: std.mem.Allocator, call: Tool.Call) !Value {
    var function_obj: Json.ObjectMap = .{};
    try function_obj.put(allocator, "name", .{ .string = call.name });
    try function_obj.put(allocator, "arguments", .{ .string = call.arguments });

    var call_obj: Json.ObjectMap = .{};
    try call_obj.put(allocator, "id", .{ .string = call.id });
    try call_obj.put(allocator, "type", .{ .string = "function" });
    try call_obj.put(allocator, "function", .{ .object = function_obj });

    return .{ .object = call_obj };
}

fn toolResultMessage(allocator: std.mem.Allocator, result: Tool.Result) !Value {
    var obj: Json.ObjectMap = .{};
    try obj.put(allocator, "role", .{ .string = "tool" });
    try obj.put(allocator, "tool_call_id", .{ .string = result.call_id });
    try obj.put(allocator, "content", .{ .string = result.output });

    return .{ .object = obj };
}

pub fn parseResponse(allocator: std.mem.Allocator, bytes: []const u8) Model.CallError!Model.Response {
    const root = Json.parseFromSliceLeaky(Value, allocator, bytes, .{}) catch return error.Failed;
    if (root != .object) return error.Failed;

    const choices = root.object.get("choices") orelse return error.Failed;
    if (choices != .array or choices.array.items.len == 0) return error.Failed;

    // 外部 JSON：先确认元素是 object，再取字段；否则 tagged union 会 panic。
    const choice = choices.array.items[0];
    if (choice != .object) return error.Failed;
    // 非流式响应与流式同一套终态校验：finish_reason 缺失或非法按瞬断/
    // 截断处理，length 截断的回答不能当完整响应提交。
    const reason = if (choice.object.get("finish_reason")) |value| switch (value) {
        .string => |s| s,
        else => return error.IncompleteStream,
    } else return error.IncompleteStream;
    if (std.mem.eql(u8, reason, "length")) return error.Truncated;
    if (!std.mem.eql(u8, reason, "stop") and !std.mem.eql(u8, reason, "tool_calls")) {
        return error.Failed;
    }
    const msg = choice.object.get("message") orelse return error.Failed;
    if (msg != .object) return error.Failed;

    const text = if (msg.object.get("content")) |c| switch (c) {
        .string => |s| try allocator.dupe(u8, s),
        else => try allocator.dupe(u8, ""),
    } else try allocator.dupe(u8, "");

    // 思维链字段：reasoning_content 优先；为空时回退到 reasoning。
    const reasoning: ?[]const u8 = blk: {
        if (nonEmptyString(msg, "reasoning_content")) |s| break :blk try allocator.dupe(u8, s);
        if (nonEmptyString(msg, "reasoning")) |s| break :blk try allocator.dupe(u8, s);
        break :blk null;
    };

    var calls: std.ArrayList(Tool.Call) = .empty;
    if (msg.object.get("tool_calls")) |tc| {
        // 部分兼容服务会显式返回 "tool_calls": null，等同于没有工具调用。
        if (tc != .null) {
            if (tc != .array) return error.Failed;
            for (tc.array.items) |item| {
                if (item != .object) return error.Failed;

                const id = stringField(item, "id") orelse return error.Failed;
                const function = item.object.get("function") orelse return error.Failed;
                if (function != .object) return error.Failed;

                const name = stringField(function, "name") orelse return error.Failed;
                const arguments = stringField(function, "arguments") orelse "{}";
                try calls.append(allocator, .{
                    .id = try allocator.dupe(u8, id),
                    .name = try allocator.dupe(u8, name),
                    .arguments = try allocator.dupe(u8, arguments),
                });
            }
        }
    }
    if (std.mem.eql(u8, reason, "tool_calls") != (calls.items.len != 0)) return error.Failed;

    return .{ .text = text, .reasoning = reasoning, .tool_calls = try calls.toOwnedSlice(allocator) };
}

pub fn nonEmptyString(object: Value, key: []const u8) ?[]const u8 {
    const s = stringField(object, key) orelse return null;
    return if (s.len == 0) null else s;
}

pub fn stringField(object: Value, key: []const u8) ?[]const u8 {
    if (object != .object) return null;
    const value = object.object.get(key) orelse return null;

    return switch (value) {
        .string => |s| s,
        else => null,
    };
}


