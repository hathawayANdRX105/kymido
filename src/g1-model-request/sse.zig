//! OpenAI 兼容 SSE 增量累积与读取。
const std = @import("std");
const types = @import("core").harness_types;
const Model = types.Model;
const Json = std.json;
const Value = Json.Value;
const Tool = types.Tool;
const messages = @import("messages.zig");
const nonEmptyString = messages.nonEmptyString;
const stringField = messages.stringField;

// ---- SSE 流式解析 ----
//
// 每一行 `data:` 都是一个完整 JSON，所以不会切坏 UTF-8；但 delta 可能只有
// role、content 可能是 null、tool_calls 按 index 分片，都要单独处理。
// 回调拿到的切片指向请求 arena，回调返回后不再保证有效。

/// 读 OpenAI 兼容的 SSE 流：一边把增量交给 sink，一边累积出完整 Response。
/// 流完整性有硬校验：必须收到 [DONE] 且 finish_reason 是终态值，
/// 否则按 typed 瞬断错误返回，Agent 从已提交历史重发同一请求。
pub fn readSse(allocator: std.mem.Allocator, reader: *std.Io.Reader, sink: ?Model.Sink, cancel: ?*const std.atomic.Value(bool)) Model.CallError!Model.Response {
    var acc: Accumulator = .{ .sink = sink };
    var line: std.Io.Writer.Allocating = .init(allocator);
    defer line.deinit();

    while (true) {
        // 复用同一块缓冲；行长度不设上限，长行也不会卡死解析。
        line.writer.end = 0;
        const framed = reader.streamDelimiter(&line.writer, '\n') catch |err| switch (err) {
            error.EndOfStream => null,
            error.ReadFailed, error.WriteFailed => {
                // 读失败/连接重置/超时（RCVTIMEO）：瞬断，交给 Agent 重试。
                std.debug.print("model: SSE 读流失败：{s}\n", .{@errorName(err)});
                return error.ReadFailed;
            },
        };

        try acc.consumeLine(allocator, line.written());

        // 取消在分片之间生效：已经收到的内容丢弃，由 Agent 记 turn_end(cancelled)。
        if (cancel) |flag| if (flag.load(.acquire)) return error.Cancelled;

        if (framed == null) break;
        reader.toss(1);
        // [DONE] 之后不再读：连接上可能还有填充数据，没有读的价值。
        if (acc.done) break;
    }

    // 流提前结束（没收到 [DONE]）：响应不完整，不能提交记录、不能派发工具。
    if (!acc.done) {
        std.debug.print("model: SSE 流提前结束（没收到 [DONE]），按不完整处理\n", .{});
        return error.IncompleteStream;
    }
    return acc.finish(allocator);
}

/// 单个 tool_call 的增量累积器：id / name / arguments 都是分片。
pub const CallBuilder = struct {
    id: std.ArrayList(u8) = .empty,
    name: std.ArrayList(u8) = .empty,
    arguments: std.ArrayList(u8) = .empty,
};

pub const Accumulator = struct {
    sink: ?Model.Sink,
    text: std.ArrayList(u8) = .empty,
    reasoning: std.ArrayList(u8) = .empty,
    calls: std.ArrayList(CallBuilder) = .empty,
    finish_reason: ?[]const u8 = null,
    /// 收到 `[DONE]` 后为 true。
    done: bool = false,
    /// 至少收到过一个带 choices 的块。
    received: bool = false,

    pub fn consumeLine(self: *Accumulator, allocator: std.mem.Allocator, raw_line: []const u8) Model.CallError!void {
        const line = std.mem.trim(u8, raw_line, " \t\r");
        if (line.len == 0) return; // 事件之间的空行
        if (line[0] == ':') return; // SSE 注释 / 心跳
        if (!std.mem.startsWith(u8, line, "data:")) return; // event: / id: / retry: 等忽略

        const data = std.mem.trim(u8, line["data:".len..], " \t");
        if (std.mem.eql(u8, data, "[DONE]")) {
            self.done = true;
            return;
        }
        return self.consumeChunk(allocator, data);
    }

    pub fn consumeChunk(self: *Accumulator, allocator: std.mem.Allocator, data: []const u8) Model.CallError!void {
        const root = Json.parseFromSliceLeaky(Value, allocator, data, .{}) catch return error.Failed;
        if (root != .object) return error.Failed;

        // 有些网关会在流末尾发一个只有 usage 的块，没有 choices，跳过。
        const choices = root.object.get("choices") orelse return;
        if (choices != .array or choices.array.items.len == 0) return;

        const choice = choices.array.items[0];
        if (choice != .object) return error.Failed;
        self.received = true;

        if (choice.object.get("finish_reason")) |reason| {
            if (reason == .string) self.finish_reason = reason.string;
        }

        const delta = choice.object.get("delta") orelse return;
        if (delta != .object) return error.Failed;

        if (nonEmptyString(delta, "content")) |text| {
            try self.text.appendSlice(allocator, text);
            self.emit(.{ .text = text });
        }

        // 思维链：reasoning_content 优先，为空时回退 reasoning。
        const thought = nonEmptyString(delta, "reasoning_content") orelse nonEmptyString(delta, "reasoning");
        if (thought) |value| {
            try self.reasoning.appendSlice(allocator, value);
            self.emit(.{ .reasoning = value });
        }

        if (delta.object.get("tool_calls")) |calls| {
            // 显式 null 等同于没有工具调用。
            if (calls == .array) {
                for (calls.array.items) |item| try self.consumeToolCall(allocator, item);
            }
        }
    }

    fn consumeToolCall(self: *Accumulator, allocator: std.mem.Allocator, item: Value) Model.CallError!void {
        if (item != .object) return error.Failed;

        // 增量按 index 分片：同一 index 的 id / name / arguments 拼到一起。
        const index: usize = if (item.object.get("index")) |value| switch (value) {
            .integer => |n| if (n >= 0) @intCast(n) else return error.Failed,
            else => return error.Failed,
        } else 0;

        while (self.calls.items.len <= index) {
            try self.calls.append(allocator, .{});
        }
        const call = &self.calls.items[index];

        if (stringField(item, "id")) |id| try call.id.appendSlice(allocator, id);
        if (item.object.get("function")) |function| {
            if (function == .object) {
                if (stringField(function, "name")) |name| try call.name.appendSlice(allocator, name);
                if (stringField(function, "arguments")) |arguments| try call.arguments.appendSlice(allocator, arguments);
            }
        }
    }

    pub fn finish(self: *Accumulator, allocator: std.mem.Allocator) Model.CallError!Model.Response {
        // 一行内容都没有、也没收到 [DONE]：不是空回答，是流根本没建立起来。
        if (!self.done) return error.IncompleteStream;

        // finish_reason 缺失或不是终态值：回答可能不完整，按瞬断处理。
        // 合法终态：stop（正常收尾）、tool_calls（工具往返）、length（截断）。
        const reason = self.finish_reason orelse return error.IncompleteStream;
        if (std.mem.eql(u8, reason, "length")) {
            // 回答被 max_tokens 截断：正文不完整，工具参数甚至可能不是合法 JSON。
            std.debug.print("model: finish_reason=length，回答被截断\n", .{});
            return error.Truncated;
        }
        if (!std.mem.eql(u8, reason, "stop") and !std.mem.eql(u8, reason, "tool_calls")) {
            return error.Failed;
        }
        // 稀疏 index 容错：部分上游（实测 minimax-m4 / deepseek-flash）的 tool_call
        // delta index 非 0 基（如 complete_task 固定 index=2），按 index 预建槽会留下
        // id/name/arguments 全空的槽位。提交前压缩掉全空槽，只保留真实调用；
        // 半空槽（有 id 没 name 之类）仍是坏帧，保持报错。
        var kept: usize = 0;
        for (self.calls.items) |builder| {
            const empty = builder.id.items.len == 0 and builder.name.items.len == 0 and builder.arguments.items.len == 0;
            if (!empty) {
                self.calls.items[kept] = builder;
                kept += 1;
            }
        }
        self.calls.shrinkRetainingCapacity(kept);

        if (std.mem.eql(u8, reason, "tool_calls") != (self.calls.items.len != 0)) return error.Failed;
        for (self.calls.items) |builder| {
            if (builder.id.items.len == 0 or builder.name.items.len == 0) return error.Failed;
        }

        const calls = try allocator.alloc(Tool.Call, self.calls.items.len);
        for (self.calls.items, 0..) |*builder, i| {
            calls[i] = .{
                .id = try builder.id.toOwnedSlice(allocator),
                .name = try builder.name.toOwnedSlice(allocator),
                .arguments = if (builder.arguments.items.len == 0)
                    try allocator.dupe(u8, "{}")
                else
                    try builder.arguments.toOwnedSlice(allocator),
            };
        }

        return .{
            .text = try self.text.toOwnedSlice(allocator),
            .reasoning = if (self.reasoning.items.len == 0) null else try self.reasoning.toOwnedSlice(allocator),
            .tool_calls = calls,
        };
    }

    fn emit(self: *Accumulator, delta: Model.Delta) void {
        if (self.sink) |sink| sink.onDelta(sink.context, delta);
    }
};
