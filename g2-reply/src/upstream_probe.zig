//! 上游渠道 HTTP 探测与模型列表拉取（仅管理面自用，不涉及数据面转发）。
const std = @import("std");

pub const HeaderKV = struct {
    name: []const u8,
    value: []const u8,
};

pub const FetchResult = struct {
    models: []const []const u8,
    /// 非 2xx 时的上游状态码；成功为 null。
    http_status: ?u16 = null,
};

pub const ProbeResult = struct {
    ok: bool,
    status_code: u16,
    latency_ms: i64,
    error_msg: []const u8,
    model: []const u8,
};

const ProtocolKind = enum {
    openai,
    openai_responses,
    anthropic,
    gemini,
    passthrough,
};

fn normalizeProtocol(channel_type: []const u8) ProtocolKind {
    var buf: [32]u8 = undefined;
    const trimmed = std.mem.trim(u8, channel_type, " \t");
    if (trimmed.len == 0) return .openai;
    if (trimmed.len > buf.len) return .passthrough;
    const lower = std.ascii.lowerString(buf[0..trimmed.len], trimmed);
    if (std.mem.eql(u8, lower, "openai")) return .openai;
    if (std.mem.eql(u8, lower, "openai-responses") or
        std.mem.eql(u8, lower, "openai-resp") or
        std.mem.eql(u8, lower, "responses")) return .openai_responses;
    if (std.mem.eql(u8, lower, "anthropic") or std.mem.eql(u8, lower, "claude")) return .anthropic;
    if (std.mem.eql(u8, lower, "gemini") or std.mem.eql(u8, lower, "google")) return .gemini;
    return .passthrough;
}

fn trimBaseUrl(base_url: []const u8) []const u8 {
    return std.mem.trimEnd(u8, std.mem.trim(u8, base_url, " \t"), "/");
}

fn buildModelsUrl(a: std.mem.Allocator, base_url: []const u8, proto: ProtocolKind) ![]const u8 {
    const base = trimBaseUrl(base_url);
    return switch (proto) {
        .gemini => if (std.mem.endsWith(u8, base, "/v1beta") or std.mem.endsWith(u8, base, "/v1"))
            std.fmt.allocPrint(a, "{s}/models", .{base})
        else
            std.fmt.allocPrint(a, "{s}/v1beta/models", .{base}),
        else => if (std.mem.endsWith(u8, base, "/v1"))
            std.fmt.allocPrint(a, "{s}/models", .{base})
        else
            std.fmt.allocPrint(a, "{s}/v1/models", .{base}),
    };
}

fn buildProbeUrl(a: std.mem.Allocator, base_url: []const u8, proto: ProtocolKind, model: []const u8) ![]const u8 {
    const base = trimBaseUrl(base_url);
    return switch (proto) {
        .anthropic => if (std.mem.endsWith(u8, base, "/v1"))
            std.fmt.allocPrint(a, "{s}/messages", .{base})
        else
            std.fmt.allocPrint(a, "{s}/v1/messages", .{base}),
        .gemini => if (std.mem.endsWith(u8, base, "/v1beta") or std.mem.endsWith(u8, base, "/v1"))
            std.fmt.allocPrint(a, "{s}/models/{s}:generateContent", .{ base, model })
        else
            std.fmt.allocPrint(a, "{s}/v1beta/models/{s}:generateContent", .{ base, model }),
        .openai_responses => if (std.mem.endsWith(u8, base, "/v1"))
            std.fmt.allocPrint(a, "{s}/responses", .{base})
        else
            std.fmt.allocPrint(a, "{s}/v1/responses", .{base}),
        else => if (std.mem.endsWith(u8, base, "/v1"))
            std.fmt.allocPrint(a, "{s}/chat/completions", .{base})
        else
            std.fmt.allocPrint(a, "{s}/v1/chat/completions", .{base}),
    };
}

fn appendAuthAndCustomHeaders(
    a: std.mem.Allocator,
    proto: ProtocolKind,
    api_key: []const u8,
    custom_headers: []const HeaderKV,
    include_content_type: bool,
) ![]std.http.Header {
    var list: std.ArrayListUnmanaged(std.http.Header) = .empty;
    if (include_content_type) {
        try list.append(a, .{ .name = "content-type", .value = "application/json" });
    }
    if (api_key.len > 0 and !customHeadersOverrideAuth(custom_headers, proto)) {
        switch (proto) {
            .anthropic => {
                try list.append(a, .{ .name = "x-api-key", .value = api_key });
                try list.append(a, .{ .name = "anthropic-version", .value = "2023-06-01" });
            },
            .gemini => {
                try list.append(a, .{ .name = "x-goog-api-key", .value = api_key });
            },
            else => {
                try list.append(a, .{
                    .name = "authorization",
                    .value = try std.fmt.allocPrint(a, "Bearer {s}", .{api_key}),
                });
            },
        }
    }
    for (custom_headers) |h| {
        if (h.name.len == 0) continue;
        try list.append(a, .{ .name = h.name, .value = h.value });
    }
    return list.toOwnedSlice(a);
}

/// 自定义请求头里若已配置该协议对应的认证头，则让自定义头覆盖派生头，
/// 避免同一请求携带两个冲突的 authorization/x-api-key。
fn customHeadersOverrideAuth(custom_headers: []const HeaderKV, proto: ProtocolKind) bool {
    const auth_name = switch (proto) {
        .anthropic => "x-api-key",
        .gemini => "x-goog-api-key",
        else => "authorization",
    };
    for (custom_headers) |h| {
        if (std.ascii.eqlIgnoreCase(h.name, auth_name)) return true;
    }
    return false;
}

pub fn headersFromSettings(a: std.mem.Allocator, settings: std.json.Value) ![]const HeaderKV {
    const obj = switch (settings) {
        .object => |m| m,
        else => return &.{},
    };
    const headers_val = obj.get("headers") orelse return &.{};
    const headers_obj = switch (headers_val) {
        .object => |m| m,
        else => return &.{},
    };
    var out: std.ArrayListUnmanaged(HeaderKV) = .empty;
    var it = headers_obj.iterator();
    while (it.next()) |entry| {
        const val = switch (entry.value_ptr.*) {
            .string => |s| s,
            else => continue,
        };
        try out.append(a, .{ .name = entry.key_ptr.*, .value = val });
    }
    return out.toOwnedSlice(a);
}

fn doHttp(
    a: std.mem.Allocator,
    io: std.Io,
    method: std.http.Method,
    url: []const u8,
    headers: []const std.http.Header,
    payload: ?[]const u8,
) !struct { status: u16, body: []const u8 } {
    var client: std.http.Client = .{ .allocator = a, .io = io };
    defer client.deinit();

    var body_writer: std.Io.Writer.Allocating = .init(a);
    errdefer body_writer.deinit();

    const res = try client.fetch(.{
        .location = .{ .url = url },
        .method = method,
        .payload = payload,
        .extra_headers = headers,
        .response_writer = &body_writer.writer,
    });
    return .{
        .status = @backingInt(res.status),
        .body = try body_writer.toOwnedSlice(),
    };
}

pub fn parseModelsResponse(a: std.mem.Allocator, proto: ProtocolKind, body: []const u8) ![]const []const u8 {
    const parsed = std.json.parseFromSliceLeaky(std.json.Value, a, body, .{}) catch return error.UpstreamBadResponse;
    const obj = switch (parsed) {
        .object => |m| m,
        else => return error.UpstreamBadResponse,
    };
    var out: std.ArrayListUnmanaged([]const u8) = .empty;
    if (proto == .gemini) {
        const models_val = obj.get("models") orelse return &.{};
        const arr = switch (models_val) {
            .array => |items| items,
            else => return &.{},
        };
        for (arr.items) |item| {
            const item_obj = switch (item) {
                .object => |m| m,
                else => continue,
            };
            const name_val = item_obj.get("name") orelse continue;
            const raw_name = switch (name_val) {
                .string => |s| s,
                else => continue,
            };
            const clean = if (std.mem.startsWith(u8, raw_name, "models/"))
                raw_name["models/".len..]
            else
                raw_name;
            if (clean.len > 0) try out.append(a, clean);
        }
        return out.toOwnedSlice(a);
    }

    const data_val = obj.get("data") orelse obj.get("models") orelse return &.{};
    const arr = switch (data_val) {
        .array => |items| items,
        else => return &.{},
    };
    for (arr.items) |item| {
        switch (item) {
            .string => |s| if (s.len > 0) try out.append(a, s),
            .object => |m| {
                const id_val = m.get("id") orelse m.get("name") orelse continue;
                const id = switch (id_val) {
                    .string => |s| s,
                    else => continue,
                };
                if (id.len > 0) try out.append(a, id);
            },
            else => {},
        }
    }
    return out.toOwnedSlice(a);
}

pub fn fetchModels(
    a: std.mem.Allocator,
    io: std.Io,
    channel_type: []const u8,
    base_url: []const u8,
    api_key: []const u8,
    custom_headers: []const HeaderKV,
) !FetchResult {
    const proto = normalizeProtocol(channel_type);
    const url = try buildModelsUrl(a, base_url, proto);
    const headers = try appendAuthAndCustomHeaders(a, proto, api_key, custom_headers, false);
    const resp = try doHttp(a, io, .GET, url, headers, null);
    if (resp.status < 200 or resp.status >= 300) {
        return .{ .models = &.{}, .http_status = resp.status };
    }
    return .{ .models = try parseModelsResponse(a, proto, resp.body) };
}

fn buildProbePayload(a: std.mem.Allocator, proto: ProtocolKind, model: []const u8) ![]const u8 {
    return switch (proto) {
        .anthropic => std.json.Stringify.valueAlloc(a, .{
            .model = model,
            .max_tokens = 1,
            .messages = &.{.{ .role = "user", .content = "hi" }},
        }, .{}),
        .gemini => std.json.Stringify.valueAlloc(a, .{
            .contents = &.{.{ .parts = &.{.{ .text = "hi" }} }},
            .generationConfig = .{ .maxOutputTokens = 1 },
        }, .{}),
        .openai_responses => std.json.Stringify.valueAlloc(a, .{
            .model = model,
            .input = "hi",
            .max_output_tokens = 1,
        }, .{}),
        else => std.json.Stringify.valueAlloc(a, .{
            .model = model,
            .max_tokens = 1,
            .messages = &.{.{ .role = "user", .content = "hi" }},
        }, .{}),
    };
}

pub fn probeChannel(
    a: std.mem.Allocator,
    io: std.Io,
    channel_type: []const u8,
    base_url: []const u8,
    api_key: []const u8,
    model: []const u8,
    custom_headers: []const HeaderKV,
) ProbeResult {
    const start_ms = std.Io.Clock.real.now(io).toMilliseconds();
    const proto = normalizeProtocol(channel_type);
    const url = buildProbeUrl(a, base_url, proto, model) catch |e| {
        return .{ .ok = false, .status_code = 0, .latency_ms = 0, .error_msg = @errorName(e), .model = model };
    };
    const headers = appendAuthAndCustomHeaders(a, proto, api_key, custom_headers, true) catch |e| {
        return .{ .ok = false, .status_code = 0, .latency_ms = 0, .error_msg = @errorName(e), .model = model };
    };
    const payload = buildProbePayload(a, proto, model) catch |e| {
        return .{ .ok = false, .status_code = 0, .latency_ms = 0, .error_msg = @errorName(e), .model = model };
    };
    const resp = doHttp(a, io, .POST, url, headers, payload) catch |e| {
        const end_ms = std.Io.Clock.real.now(io).toMilliseconds();
        return .{
            .ok = false,
            .status_code = 0,
            .latency_ms = @max(0, end_ms - start_ms),
            .error_msg = @errorName(e),
            .model = model,
        };
    };
    const end_ms = std.Io.Clock.real.now(io).toMilliseconds();
    const latency = @max(0, end_ms - start_ms);
    if (resp.status >= 200 and resp.status < 300) {
        return .{ .ok = true, .status_code = resp.status, .latency_ms = latency, .error_msg = "", .model = model };
    }
    const raw_snippet = resp.body[0..@min(resp.body.len, 240)];
    // 上游可能返回非 UTF-8 体（二进制/gzip 错误页）；原样进 JSON 会产生非法转义，
    // 落库也会污染 error_msg。此处过滤为可打印 ASCII，超长补省略号。
    var sanitized_buf: [244]u8 = undefined;
    var sanitized_len: usize = 0;
    for (raw_snippet) |byte| {
        if (byte >= 0x20 and byte < 0x7f) {
            sanitized_buf[sanitized_len] = byte;
            sanitized_len += 1;
        }
    }
    if (resp.body.len > raw_snippet.len) {
        sanitized_buf[sanitized_len] = '.';
        sanitized_buf[sanitized_len + 1] = '.';
        sanitized_buf[sanitized_len + 2] = '.';
        sanitized_len += 3;
    }
    const snippet = sanitized_buf[0..sanitized_len];
    const msg = std.fmt.allocPrint(a, "HTTP {d}: {s}", .{ resp.status, snippet }) catch "upstream HTTP error";
    return .{ .ok = false, .status_code = resp.status, .latency_ms = latency, .error_msg = msg, .model = model };
}

test "parseModelsResponse parses openai and gemini payloads" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const openai_models = try parseModelsResponse(a, .openai, "{\"data\":[{\"id\":\"gpt-4o\"},{\"id\":\"gpt-4o-mini\"}]}");
    try std.testing.expectEqual(@as(usize, 2), openai_models.len);
    try std.testing.expectEqualStrings("gpt-4o", openai_models[0]);

    const gemini_models = try parseModelsResponse(a, .gemini, "{\"models\":[{\"name\":\"models/gemini-2.5-pro\"}]}");
    try std.testing.expectEqual(@as(usize, 1), gemini_models.len);
    try std.testing.expectEqualStrings("gemini-2.5-pro", gemini_models[0]);
}

test "buildModelsUrl and buildProbeUrl handle trailing slashes and v1" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    try std.testing.expectEqualStrings("https://api.openai.com/v1/models", try buildModelsUrl(a, "https://api.openai.com/v1/", .openai));
    try std.testing.expectEqualStrings("https://api.openai.com/v1/responses", try buildProbeUrl(a, "https://api.openai.com", .openai_responses, "gpt-5"));
    try std.testing.expectEqualStrings("https://api.anthropic.com/v1/messages", try buildProbeUrl(a, "https://api.anthropic.com", .anthropic, "claude-sonnet"));
    try std.testing.expectEqualStrings("https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-pro:generateContent", try buildProbeUrl(a, "https://generativelanguage.googleapis.com", .gemini, "gemini-2.5-pro"));
}
