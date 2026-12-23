//! 模型请求实现（g1-model-request）：把统一 Model.Request 适配成内嵌 gateway 的 OpenAI 兼容调用。
//! Harness/runtime 只通过 core.harness_types.Model 接口使用本文件。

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

// ---- 模块拆分后的 SSE / 消息实现 ----
const sse = @import("sse.zig");
const messages_mod = @import("messages.zig");
const Accumulator = sse.Accumulator;
const readSse = sse.readSse;
const message = messages_mod.message;
const appendHistory = messages_mod.appendHistory;
const buildTools = messages_mod.buildTools;
const parseResponse = messages_mod.parseResponse;

// ---- g3 harness runtime 注入入口：ModelFactory + ModelSession ----

pub fn factory(gateway: *Gateway) types.ModelFactory {
    return .{ .context = gateway, .create_fn = createSession };
}

fn createSession(context: *anyopaque, allocator: std.mem.Allocator, io: std.Io, config: types.RequestConfig) anyerror!types.ModelSession {
    _ = config;
    const gateway: *Gateway = @ptrCast(@alignCast(context));
    const ptr = try allocator.create(OpenAiModel);
    errdefer allocator.destroy(ptr);
    ptr.* = OpenAiModel.init(allocator, io, .{
        .base_url = "",
        .api_key = "local",
        .model = "",
        .gateway = gateway,
    });
    return .{
        .context = ptr,
        .model = ptr.model(),
        .cancel_fn = sessionCancel,
        .deinit_fn = sessionDeinit,
    };
}

fn sessionCancel(context: *anyopaque) void {
    const ptr: *OpenAiModel = @ptrCast(@alignCast(context));
    ptr.cancel();
}

fn sessionDeinit(context: *anyopaque) void {
    const ptr: *OpenAiModel = @ptrCast(@alignCast(context));
    const allocator = ptr.allocator;
    ptr.deinit();
    allocator.destroy(ptr);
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

test "SSE：稀疏非 0 基 index，全空槽被压缩（minimax-m4/deepseek 实测形状）" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const r = try feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"content\":\"好\"}}]}",
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":2,\"id\":\"call_01\",\"type\":\"function\",\"function\":{\"name\":\"complete_task\",\"arguments\":\"\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":2,\"type\":\"function\",\"function\":{\"arguments\":\"\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":2,\"type\":\"function\",\"function\":{\"arguments\":\"{}\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"tool_calls\"}]}",
        "data: [DONE]",
    });

    try std.testing.expectEqual(@as(usize, 1), r.tool_calls.len);
    try std.testing.expectEqualStrings("call_01", r.tool_calls[0].id);
    try std.testing.expectEqualStrings("complete_task", r.tool_calls[0].name);
    try std.testing.expectEqualStrings("{}", r.tool_calls[0].arguments);
    try std.testing.expectEqualStrings("好", r.text);
}

test "SSE：乱序 index 与空槽穿插，仍按序提交真实调用" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const r = try feedSse(a, null, &.{
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":2,\"id\":\"c3\",\"function\":{\"name\":\"complete_task\",\"arguments\":\"{}\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{\"tool_calls\":[{\"index\":0,\"id\":\"c1\",\"function\":{\"name\":\"bash\",\"arguments\":\"{\\\"cmd\\\":1}\"}}]}}]}",
        "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"tool_calls\"}]}",
        "data: [DONE]",
    });

    try std.testing.expectEqual(@as(usize, 2), r.tool_calls.len);
    try std.testing.expectEqualStrings("bash", r.tool_calls[0].name);
    try std.testing.expectEqualStrings("complete_task", r.tool_calls[1].name);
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

test "Thinking 解析与线上取值" {
    try std.testing.expectEqual(Thinking.ultra, Thinking.parse("ultra").?);
    try std.testing.expect(Thinking.parse("extreme") == null);
    try std.testing.expect(Thinking.off.wire() == null);
    try std.testing.expectEqualStrings("xhigh", Thinking.xhigh.wire().?);
}

test "传输失败：响应头前断开可重试，协议与鉴权失败不重试" {
    try std.testing.expectEqual(error.ReadFailed, transportError(error.HttpConnectionClosing));
    try std.testing.expectEqual(error.ReadFailed, transportError(error.ConnectionResetByPeer));
    try std.testing.expectEqual(error.Failed, transportError(error.HttpHeadersInvalid));
    try std.testing.expectEqual(error.Failed, transportError(error.TlsInitializationFailed));
    try std.testing.expectEqual(error.OutOfMemory, transportError(error.OutOfMemory));
}
