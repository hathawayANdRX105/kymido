//! OpenAI 兼容 Chat Completions 模型请求实现（harness 内嵌模型请求层）。
//! 端点 / 密钥 / 模型名来自 Config（src/config/root.zig）。

const std = @import("std");
const builtin = @import("builtin");
const types = @import("core").harness_types;
const Tool = types.Tool;
const Record = types.record.Record;
pub const Model = types.Model;
pub const Thinking = types.Thinking;
pub const RequestConfig = types.RequestConfig;
const Context = @import("harness_context");
const assembly = @import("gateway_assembly");

const Json = std.json;
const Value = Json.Value;

/// 内嵌网关指针类型：单进程下模型请求直接调用 gateway.router.dispatch。
pub const Gateway = assembly.Gateway;

pub const OpenAiConfig = struct {
    base_url: []const u8,
    api_key: []const u8,
    model: []const u8,
    /// 非 null 时走同进程内嵌网关，不打开网络端口。
    gateway: ?*Gateway = null,
};

test "Thinking 解析与线上取值" {
    try std.testing.expectEqual(Thinking.ultra, Thinking.parse("ultra").?);
    try std.testing.expect(Thinking.parse("extreme") == null);
    try std.testing.expect(Thinking.off.wire() == null);
    try std.testing.expectEqualStrings("xhigh", Thinking.xhigh.wire().?);
}

/// 持有 HTTP 客户端与一个请求级 arena。响应内存在下一次 request 前有效。
/// 调用方必须在下次请求前把需要保留的内容复制出去。Agent 会 deepDupe 进历史。
pub const OpenAiModel = struct {
    allocator: std.mem.Allocator,
    client: std.http.Client,
    config: OpenAiConfig,
    arena: std.heap.ArenaAllocator,
    connection_mutex: std.Io.Mutex = .init,
    active_stream: ?std.Io.net.Stream = null,

    pub fn init(allocator: std.mem.Allocator, io: std.Io, config: OpenAiConfig) OpenAiModel {
        return .{
            .allocator = allocator,
            .client = .{ .allocator = allocator, .io = io },
            .config = config,
            .arena = std.heap.ArenaAllocator.init(allocator),
        };
    }

    /// 只关闭当前请求的网络方向，不释放由 request 持有的连接。
    pub fn cancel(self: *OpenAiModel) void {
        self.connection_mutex.lockUncancelable(self.client.io);
        defer self.connection_mutex.unlock(self.client.io);
        if (self.active_stream) |stream| stream.shutdown(self.client.io, .both) catch {};
    }

    pub fn deinit(self: *OpenAiModel) void {
        self.arena.deinit();
        self.client.deinit();
    }

    /// 返回的 Model 借用 self，调用方必须保证 OpenAiModel 地址稳定。
    pub fn model(self: *OpenAiModel) Model {
        return .{ .context = @ptrCast(self), .request_fn = request };
    }
};

fn request(context: *anyopaque, caller_allocator: std.mem.Allocator, value: Model.Request) Model.CallError!Model.Response {
    return requestInner(context, caller_allocator, value) catch |err| {
        if (value.cancel) |flag| if (flag.load(.acquire)) return error.Cancelled;
        return err;
    };
}

fn requestInner(context: *anyopaque, caller_allocator: std.mem.Allocator, value: Model.Request) Model.CallError!Model.Response {
    const self: *OpenAiModel = @ptrCast(@alignCast(context));
    _ = self.arena.reset(.retain_capacity);
    const allocator = self.arena.allocator();

    var messages: Json.Array = .init(allocator);
    if (value.system.len != 0) try messages.append(try message(allocator, "system", value.system));
    if (value.reminder) |reminder| try messages.append(try message(allocator, "system", reminder));
    try appendHistory(allocator, &messages, value.history, value.context_options);

    var body: Json.ObjectMap = .{};
    const cfg = value.request_config;
    const model_name = if (cfg) |c| (c.model orelse self.config.model) else self.config.model;
    try body.put(allocator, "model", .{ .string = model_name });
    try body.put(allocator, "messages", .{ .array = messages });
    try body.put(allocator, "stream", .{ .bool = true });
    if (try buildTools(allocator, value.tools)) |tools| try body.put(allocator, "tools", tools);
    if (cfg) |c| {
        if (c.thinking.wire()) |effort| try body.put(allocator, "reasoning_effort", .{ .string = effort });
        if (c.output_max > 0) try body.put(allocator, "max_tokens", .{ .integer = c.output_max });
    }

    const payload = Json.Stringify.valueAlloc(allocator, Value{ .object = body }, .{}) catch return error.OutOfMemory;

    const custom_headers = if (cfg) |c| c.headers else &.{};
    if (self.config.gateway) |gateway| {
        return requestGateway(gateway, allocator, payload, custom_headers, value, caller_allocator);
    }

    const base_url = std.mem.trimEnd(u8, if (cfg) |c| (c.base_url orelse self.config.base_url) else self.config.base_url, "/");
    const url = std.fmt.allocPrint(allocator, "{s}/chat/completions", .{base_url}) catch return error.OutOfMemory;
    const uri = std.Uri.parse(url) catch return error.Failed;
    const overrides_auth = for (custom_headers) |header| {
        if (std.ascii.eqlIgnoreCase(header.name, "authorization")) break true;
    } else false;
    var headers: std.ArrayList(std.http.Header) = .empty;
    if (!overrides_auth) {
        const api_key = if (cfg) |c| (c.api_key orelse self.config.api_key) else self.config.api_key;
        const auth = std.fmt.allocPrint(allocator, "Bearer {s}", .{api_key}) catch return error.OutOfMemory;
        try headers.append(allocator, .{ .name = "Authorization", .value = auth });
    }
    try headers.appendSlice(allocator, &.{
        .{ .name = "Content-Type", .value = "application/json" },
        .{ .name = "Accept", .value = "text/event-stream" },
    });
    try headers.appendSlice(allocator, custom_headers);
    var req = self.client.request(.POST, uri, .{ .extra_headers = headers.items }) catch |err| {
        std.debug.print("model request failed: {s}\n", .{@errorName(err)});
        return transportError(err);
    };
    defer req.deinit();
    self.connection_mutex.lockUncancelable(self.client.io);
    self.active_stream = req.connection.?.stream_reader.stream;
    self.connection_mutex.unlock(self.client.io);
    defer {
        self.connection_mutex.lockUncancelable(self.client.io);
        self.active_stream = null;
        self.connection_mutex.unlock(self.client.io);
    }
    if (value.cancel) |flag| if (flag.load(.acquire)) return error.Cancelled;

    // 上游 SSE 长时间无数据时让读操作超时失败：
    // turn 以 failed 收尾并回 ACP 响应，而不是永久停在 modeling。
    if (builtin.os.tag != .windows) {
        if (req.connection) |conn| {
            const idle: std.posix.timeval = .{ .sec = 180, .usec = 0 };
            std.posix.setsockopt(
                conn.stream_reader.stream.socket.handle,
                std.posix.SOL.SOCKET,
                std.posix.SO.RCVTIMEO,
                std.mem.asBytes(&idle),
            ) catch {};
        }
    }

    sendBody(&req, payload) catch |err| {
        std.debug.print("model request failed: {s}\n", .{@errorName(err)});
        return transportError(err);
    };

    var redirect_buffer: [8 * 1024]u8 = undefined;
    var response = req.receiveHead(&redirect_buffer) catch |err| {
        std.debug.print("model response failed: {s}\n", .{@errorName(err)});
        return transportError(err);
    };

    // head 的指针在 body stream 初始化后会失效，必须先把要用的字段取完。
    const status_ok = response.head.status == .ok;
    const status_code = @backingInt(response.head.status);
    const is_sse = if (response.head.content_type) |content_type|
        std.mem.indexOf(u8, content_type, "text/event-stream") != null
    else
        false;

    var transfer_buffer: [16 * 1024]u8 = undefined;
    const decompress_buffer: []u8 = switch (response.head.content_encoding) {
        .identity => &.{},
        .zstd => try allocator.alloc(u8, std.compress.zstd.default_window_len),
        .deflate, .gzip => try allocator.alloc(u8, std.compress.flate.max_window_len),
        .compress => return error.Failed,
    };
    var decompress: std.http.Decompress = undefined;
    const reader = response.readerDecompressing(&transfer_buffer, &decompress, decompress_buffer);

    if (!status_ok) {
        var error_body: std.Io.Writer.Allocating = .init(allocator);
        _ = reader.streamRemaining(&error_body.writer) catch {};
        std.debug.print("model HTTP {d}: {s}\n", .{ @backingInt(response.head.status), preview(error_body.written()) });
        if (status_code == 401 or status_code == 403) return error.AuthenticationFailed;
        if (status_code == 408 or status_code == 429 or status_code >= 500) return error.UpstreamUnavailable;
        return error.Failed;
    }

    // 有些兼容网关会忽略 stream=true 直接回 JSON，按 content-type 分流。

    const parsed = if (is_sse)
        try readSse(allocator, reader, value.sink, value.cancel)
    else readPlain: {
        var response_body: std.Io.Writer.Allocating = .init(allocator);
        _ = reader.streamRemaining(&response_body.writer) catch |err| {
            std.debug.print("model body failed: {s}\n", .{@errorName(err)});
            // 读方向断开是瞬断：Agent 有界重试同一请求。
            return error.ReadFailed;
        };
        break :readPlain parseResponse(allocator, response_body.written()) catch |err| {
            std.debug.print("model response invalid: {s}: {s}\n", .{ @errorName(err), preview(response_body.written()) });
            return err;
        };
    };
    if (!is_sse) if (value.sink) |sink| {
        if (parsed.reasoning) |text| sink.emit(.{ .reasoning = text });
        if (parsed.text.len != 0) sink.emit(.{ .text = parsed.text });
    };

    // 解析用请求 arena。返回给调用方的内存必须由 caller_allocator 拥有，
    // 否则工具重入模型即 subagent 时，arena reset 会让这些指针悬垂。
    return parsed.deepDupe(caller_allocator) catch return error.OutOfMemory;
}

/// 同进程内嵌网关路径：构造与 HTTP 相同的 JSON 请求，直接调用 gateway router，
/// 解析返回的 JSON 或 SSE 字节流。不经控制面 HTTP、不占用监听端口。
fn requestGateway(
    gateway: *Gateway,
    allocator: std.mem.Allocator,
    payload: []const u8,
    custom_headers: []const std.http.Header,
    value: Model.Request,
    caller_allocator: std.mem.Allocator,
) Model.CallError!Model.Response {
    var headers: std.ArrayList(assembly.Header) = .empty;
    try headers.append(allocator, .{ .name = "Content-Type", .value = "application/json" });
    try headers.append(allocator, .{ .name = "Accept", .value = "text/event-stream" });
    try headers.append(allocator, .{ .name = "Authorization", .value = "Bearer local" });
    for (custom_headers) |header| {
        try headers.append(allocator, .{ .name = header.name, .value = header.value });
    }

    var response = gateway.router.dispatch(allocator, "POST", "/v1/chat/completions", headers.items, payload, "127.0.0.1") catch |err| {
        std.debug.print("embedded gateway request failed: {s}\n", .{@errorName(err)});
        return if (err == error.OutOfMemory) error.OutOfMemory else error.Failed;
    };
    defer response.deinit();

    if (response.status != 200) {
        var error_body: std.Io.Writer.Allocating = .init(allocator);
        collectGatewayBody(&response, &error_body.writer) catch {};
        std.debug.print("model gateway {d}: {s}\n", .{ response.status, preview(error_body.written()) });
        if (response.status == 401 or response.status == 403) return error.AuthenticationFailed;
        if (response.status == 408 or response.status == 429 or response.status >= 500) return error.UpstreamUnavailable;
        return error.Failed;
    }

    const is_sse = if (response.header("content-type")) |content_type|
        std.mem.indexOf(u8, content_type, "text/event-stream") != null
    else
        false;

    const parsed = if (is_sse)
        try readGatewaySse(allocator, &response, value.sink, value.cancel)
    else readPlain: {
        var response_body: std.Io.Writer.Allocating = .init(allocator);
        collectGatewayBody(&response, &response_body.writer) catch |err| {
            std.debug.print("model gateway body failed: {s}\n", .{@errorName(err)});
            return error.ReadFailed;
        };
        break :readPlain parseResponse(allocator, response_body.written()) catch |err| {
            std.debug.print("model gateway response invalid: {s}: {s}\n", .{ @errorName(err), preview(response_body.written()) });
            return err;
        };
    };
    if (!is_sse) if (value.sink) |sink| {
        if (parsed.reasoning) |text| sink.emit(.{ .reasoning = text });
        if (parsed.text.len != 0) sink.emit(.{ .text = parsed.text });
    };

    return parsed.deepDupe(caller_allocator) catch return error.OutOfMemory;
}

fn collectGatewayBody(response: *assembly.Response, writer: *std.Io.Writer) !void {
    switch (response.body) {
        .empty => {},
        .bytes => |bytes| try writer.writeAll(bytes),
        .stream => |stream| {
            while (try stream.next()) |chunk| try writer.writeAll(chunk);
        },
    }
}

fn readGatewaySse(
    allocator: std.mem.Allocator,
    response: *assembly.Response,
    sink: ?Model.Sink,
    cancel: ?*const std.atomic.Value(bool),
) Model.CallError!Model.Response {
    var acc: Accumulator = .{ .sink = sink };
    var pending: std.ArrayList(u8) = .empty;
    defer pending.deinit(allocator);

    switch (response.body) {
        .empty => {},
        .bytes => |bytes| try feedGatewaySseBytes(allocator, &acc, &pending, bytes, cancel),
        .stream => |stream| {
            while (!acc.done) {
                if (cancel) |flag| if (flag.load(.acquire)) return error.Cancelled;
                const chunk = stream.next() catch |err| {
                    std.debug.print("model: 网关 SSE 读流失败：{s}\n", .{@errorName(err)});
                    return error.ReadFailed;
                } orelse break;
                try feedGatewaySseBytes(allocator, &acc, &pending, chunk, cancel);
            }
        },
    }
    if (!acc.done and pending.items.len > 0) try acc.consumeLine(allocator, pending.items);
    if (cancel) |flag| if (flag.load(.acquire)) return error.Cancelled;
    if (!acc.done) {
        std.debug.print("model: 网关 SSE 流提前结束（没收到 [DONE]），按不完整处理\n", .{});
        return error.IncompleteStream;
    }
    return acc.finish(allocator) catch |err| {
        std.debug.print("model: 网关 SSE 收尾失败：{s} finish_reason={s} calls={d} done={}\n", .{ @errorName(err), acc.finish_reason orelse "<null>", acc.calls.items.len, acc.done });
        return err;
    };
}

fn feedGatewaySseBytes(
    allocator: std.mem.Allocator,
    acc: *Accumulator,
    pending: *std.ArrayList(u8),
    bytes: []const u8,
    cancel: ?*const std.atomic.Value(bool),
) Model.CallError!void {
    for (bytes) |byte| {
        if (byte == '\n') {
            acc.consumeLine(allocator, pending.items) catch |err| {
                std.debug.print("model: 网关 SSE 行解析失败：{s}\n", .{@errorName(err)});
                return err;
            };
            pending.clearRetainingCapacity();
            if (acc.done) return;
            if (cancel) |flag| if (flag.load(.acquire)) return error.Cancelled;
        } else {
            pending.append(allocator, byte) catch return error.OutOfMemory;
        }
    }
}

/// 只有明确的网络瞬断可重试；TLS/配置/协议失败保持永久失败。
fn transportError(err: anyerror) Model.CallError {
    return switch (err) {
        error.OutOfMemory => error.OutOfMemory,
        error.ConnectionResetByPeer, error.ConnectionTimedOut, error.ConnectionRefused, error.NetworkUnreachable, error.HostUnreachable, error.HttpConnectionClosing, error.ReadFailed, error.WriteFailed => error.ReadFailed,
        else => error.Failed,
    };
}

test "传输失败：响应头前断开可重试，协议与鉴权失败不重试" {
    try std.testing.expectEqual(error.ReadFailed, transportError(error.HttpConnectionClosing));
    try std.testing.expectEqual(error.ReadFailed, transportError(error.ConnectionResetByPeer));
    try std.testing.expectEqual(error.Failed, transportError(error.HttpHeadersInvalid));
    try std.testing.expectEqual(error.Failed, transportError(error.TlsInitializationFailed));
    try std.testing.expectEqual(error.OutOfMemory, transportError(error.OutOfMemory));
}

fn sendBody(req: *std.http.Client.Request, payload: []const u8) !void {
    req.transfer_encoding = .{ .content_length = payload.len };
    var body = try req.sendBodyUnflushed(&.{});
    try body.writer.writeAll(payload);
    try body.end();
    try req.connection.?.flush();
}

fn preview(bytes: []const u8) []const u8 {
    return bytes[0..@min(bytes.len, 300)];
}

// ---- SSE 流式解析 ----
//
// 每一行 `data:` 都是一个完整 JSON，所以不会切坏 UTF-8；但 delta 可能只有
// role、content 可能是 null、tool_calls 按 index 分片，都要单独处理。
// 回调拿到的切片指向请求 arena，回调返回后不再保证有效。

/// 读 OpenAI 兼容的 SSE 流：一边把增量交给 sink，一边累积出完整 Response。
/// 流完整性有硬校验：必须收到 [DONE] 且 finish_reason 是终态值，
/// 否则按 typed 瞬断错误返回，Agent 从已提交历史重发同一请求。
fn readSse(allocator: std.mem.Allocator, reader: *std.Io.Reader, sink: ?Model.Sink, cancel: ?*const std.atomic.Value(bool)) Model.CallError!Model.Response {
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
const CallBuilder = struct {
    id: std.ArrayList(u8) = .empty,
    name: std.ArrayList(u8) = .empty,
    arguments: std.ArrayList(u8) = .empty,
};

const Accumulator = struct {
    sink: ?Model.Sink,
    text: std.ArrayList(u8) = .empty,
    reasoning: std.ArrayList(u8) = .empty,
    calls: std.ArrayList(CallBuilder) = .empty,
    finish_reason: ?[]const u8 = null,
    /// 收到 `[DONE]` 后为 true。
    done: bool = false,
    /// 至少收到过一个带 choices 的块。
    received: bool = false,

    fn consumeLine(self: *Accumulator, allocator: std.mem.Allocator, raw_line: []const u8) Model.CallError!void {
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

    fn consumeChunk(self: *Accumulator, allocator: std.mem.Allocator, data: []const u8) Model.CallError!void {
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

    fn finish(self: *Accumulator, allocator: std.mem.Allocator) Model.CallError!Model.Response {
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

/// 把记录历史转成 OpenAI messages。
/// 同一次 assistant 响应里的 content 与多个 tool_calls 必须合成一条消息，
/// 否则并行工具调用回放不符合协议。单独的 reasoning 记录不回传。
/// 压缩：检查点边界之前的记录不发；S1/S2 在这层改写旧工具输出（records 不动）。
fn appendHistory(allocator: std.mem.Allocator, messages: *Json.Array, history: []const Record, options: Context.Options) !void {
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

fn buildTools(allocator: std.mem.Allocator, specs: []const Tool) !?Value {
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

fn message(allocator: std.mem.Allocator, role: []const u8, content: []const u8) !Value {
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

fn parseResponse(allocator: std.mem.Allocator, bytes: []const u8) Model.CallError!Model.Response {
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

fn nonEmptyString(object: Value, key: []const u8) ?[]const u8 {
    const s = stringField(object, key) orelse return null;
    return if (s.len == 0) null else s;
}

fn stringField(object: Value, key: []const u8) ?[]const u8 {
    if (object != .object) return null;
    const value = object.object.get(key) orelse return null;

    return switch (value) {
        .string => |s| s,
        else => null,
    };
}

// ---- 测试 ----

/// 收集增量用的替身 sink。
const DeltaCollector = struct {
    deltas: std.ArrayList(Model.Delta) = .empty,

    fn onDelta(context: *anyopaque, delta: Model.Delta) void {
        const self: *DeltaCollector = @ptrCast(@alignCast(context));
        self.deltas.append(std.testing.allocator, delta) catch unreachable;
    }

    fn deinit(self: *DeltaCollector) void {
        self.deltas.deinit(std.testing.allocator);
    }
};

fn feedSse(allocator: std.mem.Allocator, sink: ?Model.Sink, lines: []const []const u8) !Model.Response {
    var acc: Accumulator = .{ .sink = sink };
    for (lines) |line| try acc.consumeLine(allocator, line);
    return acc.finish(allocator);
}

test "SSE：文本与思维链增量，sink 收到每个分片" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    var collector: DeltaCollector = .{};
    defer collector.deinit();
    const sink = Model.Sink{ .context = &collector, .onDelta = DeltaCollector.onDelta };

    const r = try feedSse(a, sink, &.{
        "data: {\"choices\":[{\"delta\":{\"role\":\"assistant\"}}]}", // 只有 role，无内容
        "data: {\"choices\":[{\"delta\":{\"reasoning_content\":\"思考一\"}}]}", // 思维链分片
        "", // 事件间空行
        "data: {\"choices\":[{\"delta\":{\"content\":\"你\"}}]}",
        ": keep-alive", // SSE 注释 / 心跳
        "data: {\"choices\":[{\"delta\":{\"content\":\"好\",\"reasoning_content\":\"思考二\"}}]}",
        "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"stop\"}]}",
        "data: [DONE]",
    });

    try std.testing.expectEqualStrings("你好", r.text);
    try std.testing.expectEqualStrings("思考一思考二", r.reasoning.?);
    try std.testing.expectEqual(@as(usize, 0), r.tool_calls.len);

    // sink 只收增量，且顺序与内容一致；role/空行/注释不算增量。
    // 同一个 delta 里 content 和 reasoning 都有时，先 text 后 reasoning。
    try std.testing.expectEqual(@as(usize, 4), collector.deltas.items.len);
    try std.testing.expectEqualStrings("思考一", collector.deltas.items[0].reasoning);
    try std.testing.expectEqualStrings("你", collector.deltas.items[1].text);
    try std.testing.expectEqualStrings("好", collector.deltas.items[2].text);
    try std.testing.expectEqualStrings("思考二", collector.deltas.items[3].reasoning);
}

test "SSE：tool_calls 按 index 拼碎片" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const r = try feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":0,\"id\":\"c1\",\"function\":{\"name\":\"rea\",\"arguments\":\"{\\\"fi\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":1,\"id\":\"c2\",\"function\":{\"name\":\"g\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":0,\"function\":{\"name\":\"l\",\"arguments\":\"le\\\":1}\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"tool_calls\"}]}",
        "data: [DONE]",
    });

    try std.testing.expectEqual(@as(usize, 2), r.tool_calls.len);
    try std.testing.expectEqualStrings("c1", r.tool_calls[0].id);
    try std.testing.expectEqualStrings("real", r.tool_calls[0].name);
    try std.testing.expectEqualStrings("{\"file\":1}", r.tool_calls[0].arguments);
    try std.testing.expectEqualStrings("c2", r.tool_calls[1].id);
    try std.testing.expectEqualStrings("g", r.tool_calls[1].name);
    try std.testing.expectEqualStrings("{}", r.tool_calls[1].arguments);
}

test "SSE：只有 usage 的收尾块没有 choices，跳过" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const r = try feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"content\":\"hi\"}}]}",
        "data: {\"choices\":[],\"usage\":{\"total_tokens\":7}}",
        "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"stop\"}]}",
        "data: [DONE]",
    });
    try std.testing.expectEqualStrings("hi", r.text);
}

test "SSE：缺 [DONE] 或不完整收尾返回 IncompleteStream，length 返回 Truncated" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    // EOF 时没有 [DONE]：即使收到了内容与 finish_reason，也算不完整。
    try std.testing.expectError(error.IncompleteStream, feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"content\":\"hi\"},\"finish_reason\":\"stop\"}]}",
    }));
    // [DONE] 齐了但 finish_reason 缺失：无法确认终态，按不完整处理。
    try std.testing.expectError(error.IncompleteStream, feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"content\":\"hi\"}}]}",
        "data: [DONE]",
    }));
    // 明确的永久终态不可作为网络瞬断反复重试。
    try std.testing.expectError(error.Failed, feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"content\":\"hi\"},\"finish_reason\":\"content_filter\"}]}",
        "data: [DONE]",
    }));
    // max_tokens 截断：typed 截断错误，不能当完整响应提交。
    try std.testing.expectError(error.Truncated, feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"content\":\"hi\"},\"finish_reason\":\"length\"}]}",
        "data: [DONE]",
    }));
}

test "SSE：畸形行返回 Failed 而不是 panic" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    try std.testing.expectError(error.Failed, feedSse(a, null, &.{"data: not json"}));
    try std.testing.expectError(error.Failed, feedSse(a, null, &.{"data: {\"choices\":[\"x\"]}"}));
    try std.testing.expectError(error.Failed, feedSse(a, null, &.{"data: {\"choices\":[{\"delta\":[1]}]}"}));
    try std.testing.expectError(error.Failed, feedSse(a, null, &.{"data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":-1}]}}]}"}));
    try std.testing.expectError(error.IncompleteStream, feedSse(a, null, &.{""}));
}

test "SSE：tool_calls 显式 null 视为无工具调用" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const r = try feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"content\":\"ok\",\"tool_calls\":null}}]}",
        "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"stop\"}]}",
        "data: [DONE]",
    });
    try std.testing.expectEqualStrings("ok", r.text);
    try std.testing.expectEqual(@as(usize, 0), r.tool_calls.len);
}

test "SSE：reasoning 字段回退" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const r = try feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"reasoning\":\"fallback\",\"content\":\"x\"}}]}",
        "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"stop\"}]}",
        "data: [DONE]",
    });
    try std.testing.expectEqualStrings("fallback", r.reasoning.?);
}

test "parseResponse：普通文本" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const r = try parseResponse(arena.allocator(), "{\"choices\":[{\"finish_reason\":\"stop\",\"message\":{\"role\":\"assistant\",\"content\":\"hello\"}}]}");
    try std.testing.expectEqualStrings("hello", r.text);
    try std.testing.expect(r.reasoning == null);
    try std.testing.expectEqual(@as(usize, 0), r.tool_calls.len);
}

test "parseResponse：reasoning_content 优先，空时回退 reasoning" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const r1 = try parseResponse(a, "{\"choices\":[{\"finish_reason\":\"stop\",\"message\":{\"content\":\"hi\",\"reasoning_content\":\"think\"}}]}");
    try std.testing.expectEqualStrings("think", r1.reasoning.?);

    const r2 = try parseResponse(a, "{\"choices\":[{\"finish_reason\":\"stop\",\"message\":{\"content\":\"hi\",\"reasoning_content\":\"\",\"reasoning\":\"fallback\"}}]}");
    try std.testing.expectEqualStrings("fallback", r2.reasoning.?);

    const r3 = try parseResponse(a, "{\"choices\":[{\"finish_reason\":\"stop\",\"message\":{\"content\":\"hi\"}}]}");
    try std.testing.expect(r3.reasoning == null);
}

test "parseResponse：畸形 choices 返回 Failed 而不是 panic" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    try std.testing.expectError(error.Failed, parseResponse(a, "{\"choices\":[\"not-an-object\"]}"));
    try std.testing.expectError(error.Failed, parseResponse(a, "{\"choices\":[null]}"));
    try std.testing.expectError(error.Failed, parseResponse(a, "{\"choices\":[]}"));
    try std.testing.expectError(error.Failed, parseResponse(a, "not json"));
}

test "parseResponse：多个 tool_calls" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const r = try parseResponse(arena.allocator(), "{\"choices\":[{\"finish_reason\":\"tool_calls\",\"message\":{\"content\":null,\"tool_calls\":[" ++
        "{\"id\":\"c1\",\"function\":{\"name\":\"f\",\"arguments\":\"{}\"}}," ++
        "{\"id\":\"c2\",\"function\":{\"name\":\"g\",\"arguments\":\"{}\"}}]}}]}");
    try std.testing.expectEqualStrings("", r.text);
    try std.testing.expectEqual(@as(usize, 2), r.tool_calls.len);
    try std.testing.expectEqualStrings("c1", r.tool_calls[0].id);
    try std.testing.expectEqualStrings("g", r.tool_calls[1].name);
}

test "历史回放：content 与多个 tool_calls 合并成一条 assistant 消息" {
    const records = [_]Record{
        .{ .id = 1, .parent_id = null, .turn_id = 1, .part = .{ .input = "hi" } },
        .{ .id = 2, .parent_id = 1, .turn_id = 1, .part = .{ .assistant = "plan" } },
        .{ .id = 3, .parent_id = 2, .turn_id = 1, .part = .{ .tool_call = .{ .id = "c1", .name = "f", .arguments = "{}" } } },
        .{ .id = 4, .parent_id = 3, .turn_id = 1, .part = .{ .tool_call = .{ .id = "c2", .name = "g", .arguments = "{}" } } },
        .{ .id = 5, .parent_id = 4, .turn_id = 1, .part = .{ .tool_result = .{ .call_id = "c1", .output = "ok", .failed = false } } },
    };

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var messages: Json.Array = .init(a);
    try appendHistory(a, &messages, &records, Context.Options.initial);

    try std.testing.expectEqual(@as(usize, 3), messages.items.len);
    const assistant = messages.items[1];
    try std.testing.expect(assistant == .object);
    try std.testing.expectEqualStrings("plan", assistant.object.get("content").?.string);
    try std.testing.expectEqual(@as(usize, 2), assistant.object.get("tool_calls").?.array.items.len);
    try std.testing.expectEqualStrings("tool", messages.items[2].object.get("role").?.string);
}

test "parseResponse：tool_calls 为 null 时视为无工具调用" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const r = try parseResponse(arena.allocator(), "{\"choices\":[{\"finish_reason\":\"stop\",\"message\":{\"content\":\"hi\",\"tool_calls\":null}}]}");
    try std.testing.expectEqualStrings("hi", r.text);
    try std.testing.expectEqual(@as(usize, 0), r.tool_calls.len);
}

test "parseResponse：finish_reason 缺失或不合法按不完整/截断处理" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    try std.testing.expectError(error.IncompleteStream, parseResponse(a, "{\"choices\":[{\"message\":{\"content\":\"hi\"}}]}"));
    try std.testing.expectError(error.Failed, parseResponse(a, "{\"choices\":[{\"finish_reason\":\"content_filter\",\"message\":{\"content\":\"hi\"}}]}"));
    try std.testing.expectError(error.Truncated, parseResponse(a, "{\"choices\":[{\"finish_reason\":\"length\",\"message\":{\"content\":\"hi\"}}]}"));
}

test "历史回放：final 记录按 assistant 角色发送" {
    const records = [_]Record{
        .{ .id = 1, .parent_id = null, .turn_id = 1, .part = .{ .input = "hi" } },
        .{ .id = 2, .parent_id = 1, .turn_id = 1, .part = .{ .final = "report" } },
    };

    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    var messages: Json.Array = .init(arena.allocator());
    try appendHistory(arena.allocator(), &messages, &records, Context.Options.initial);

    try std.testing.expectEqual(@as(usize, 2), messages.items.len);
    try std.testing.expectEqualStrings("assistant", messages.items[1].object.get("role").?.string);
    try std.testing.expectEqualStrings("report", messages.items[1].object.get("content").?.string);
}
