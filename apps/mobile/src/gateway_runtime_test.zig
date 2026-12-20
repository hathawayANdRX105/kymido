const std = @import("std");

const runtime_mod = @import("gateway_runtime.zig");
const catalog_mod = @import("gateway_catalog.zig");
const assembly = @import("gateway_assembly");
const gateway_core = @import("gateway_core");
const catalog_wire = @import("catalog_wire");
const config_mod = @import("g3_config");
const http_serve = @import("http_serve");

fn buildCatalog(allocator: std.mem.Allocator, with_channel: bool) !catalog_mod.Catalog {
    var wire = catalog_wire.CatalogWire.empty;
    if (with_channel) {
        wire.channels = try allocator.alloc(gateway_core.ChannelRecord, 1);
        errdefer wire.deinit(allocator);
        wire.channels[0] = .{
            .meta = .{
                .key = try allocator.dupe(u8, "ch-1"),
                .schema_version = 3,
                .logical_version = 0,
                .origin = try allocator.dupe(u8, "db"),
                .updated_at = .epoch,
            },
            .name = try allocator.dupe(u8, "Primary"),
            .provider_type = try allocator.dupe(u8, "openai"),
            .base_url = try allocator.dupe(u8, "https://up.example/v1"),
            .keys = try allocator.alloc(gateway_core.records.ChannelKey, 1),
            .max_concurrency = 4,
            .status = 1,
        };
        wire.channels[0].keys[0] = .{
            .index = 0,
            .secret = try allocator.dupe(u8, "sk-a"),
            .rpm_limit = 0,
        };

        wire.units = try allocator.alloc(gateway_core.RouteUnitRecord, 1);
        errdefer wire.deinit(allocator);
        wire.units[0] = .{
            .meta = .{
                .key = try allocator.dupe(u8, "unit-1"),
                .schema_version = 5,
                .logical_version = 0,
                .origin = try allocator.dupe(u8, "db"),
                .updated_at = .epoch,
            },
            .group = try allocator.dupe(u8, "default"),
            .public_model = try allocator.dupe(u8, "gpt-public"),
            .channel_key = try allocator.dupe(u8, "ch-1"),
            .key_index = 0,
            .upstream_model = try allocator.dupe(u8, "gpt-real"),
            .layer_strategy = try allocator.dupe(u8, "priority"),
            .selector = try allocator.dupe(u8, "p2c"),
            .priority = 1,
            .context_window = 0,
            .weight = 1,
            .status = 1,
        };
    }
    defer wire.deinit(allocator);
    return catalog_mod.Catalog.fromWire(allocator, &wire);
}

const LoaderState = struct {
    loads: usize = 0,
    with_channel: bool = false,
};

fn testLoader(context: *anyopaque, allocator: std.mem.Allocator) anyerror!catalog_mod.Catalog {
    const state: *LoaderState = @ptrCast(@alignCast(context));
    state.loads += 1;
    return buildCatalog(allocator, state.with_channel);
}

const RecordingSink = struct {
    count: usize = 0,
    fn record(context: *anyopaque, _: *const catalog_mod.UsageEvent) anyerror!void {
        const self: *RecordingSink = @ptrCast(@alignCast(context));
        self.count += 1;
    }
};

fn testConfig() config_mod.GatewayConfig {
    var cfg = config_mod.GatewayConfig{};
    cfg.reload_secs = 0;
    cfg.retry_max_attempts = 2;
    cfg.retry_total_budget_ms = 1_234;
    cfg.first_byte_timeout_ms = 5_678;
    cfg.selector = "round_robin";
    cfg.sticky_enabled = false;
    cfg.digest_enabled = true;
    cfg.token_tpm_default = 111;
    cfg.ratelimit_max_requests = 7;
    cfg.ratelimit_window_seconds = 9;
    cfg.global_max_concurrency = 3;
    return cfg;
}

test "assemblyConfig 把 GatewayConfig 映射为装配启动值" {
    const mapped = runtime_mod.assemblyConfig(testConfig());
    try std.testing.expectEqual(@as(u32, 2), mapped.retry_policy.max_attempts);
    try std.testing.expectEqual(@as(u64, 1_234), mapped.retry_policy.total_budget_ms);
    try std.testing.expectEqual(@as(u64, 5_678), mapped.timeouts.first_byte_ms);
    try std.testing.expectEqual(assembly.SelectorKind.round_robin, mapped.selector);
    try std.testing.expect(!mapped.sticky_enabled);
    try std.testing.expect(mapped.digest_enabled);
    try std.testing.expectEqual(@as(u64, 111), mapped.token_tpm_default);
    try std.testing.expectEqual(@as(u32, 7), mapped.ratelimit_max_requests);
    try std.testing.expectEqual(@as(u32, 9), mapped.ratelimit_window_seconds);
    try std.testing.expectEqual(@as(u32, 3), mapped.global_max_concurrency);
}

test "Runtime 首次加载发布快照，reloadOnce 发布新目录并排空结算" {
    var state = LoaderState{ .with_channel = false };
    var recorder: RecordingSink = .{};
    var discard_buffer: [64]u8 = undefined;
    var writer = std.Io.Writer.Discarding.init(&discard_buffer);

    var runtime = try runtime_mod.Runtime.init(
        std.testing.io,
        testConfig(),
        .{ .context = &state, .load_fn = testLoader },
        .{ .context = &recorder, .record_fn = RecordingSink.record },
        &writer.writer,
    );
    defer runtime.deinit();
    try std.testing.expectEqual(@as(usize, 1), state.loads);

    {
        const lease = runtime.gateway.dispatcher.acquireSnapshot().?;
        defer lease.release();
        try std.testing.expectEqual(@as(usize, 0), lease.value.channelCount());
    }

    // 管理面新增目录后重载：新快照发布。
    state.with_channel = true;
    try runtime.reloadOnce();
    try std.testing.expectEqual(@as(usize, 2), state.loads);
    {
        const lease = runtime.gateway.dispatcher.acquireSnapshot().?;
        defer lease.release();
        try std.testing.expectEqual(@as(usize, 1), lease.value.channelCount());
        try std.testing.expectEqual(@as(usize, 1), lease.value.unitCount());
    }

    // 结算事件交给注入的 Recorder。
    const sink = runtime.sink.?;
    var event = catalog_mod.UsageEvent{
        .token_key = "tok",
        .user_key = "local",
        .channel_key = "ch-1",
        .route_unit_key = "unit-1",
        .public_model = "gpt-public",
        .upstream_model = "gpt-real",
        .prompt_tokens = 1,
        .completion_tokens = 2,
        .cached_tokens = 0,
        .is_stream = true,
        .first_token_ms = 1,
        .duration_ms = 2,
        .cost = 100,
        .status_code = 200,
        .error_message = null,
        .finish_reason = "stop",
    };
    sink.submit(&event);
    sink.flush();
    try std.testing.expectEqual(@as(usize, 1), recorder.count);
}

test "Runtime 周期重载线程可启动并停止" {
    var state = LoaderState{ .with_channel = false };
    var recorder: RecordingSink = .{};
    var discard_buffer: [64]u8 = undefined;
    var writer = std.Io.Writer.Discarding.init(&discard_buffer);

    var cfg = testConfig();
    cfg.reload_secs = 1;
    var runtime = try runtime_mod.Runtime.init(
        std.testing.io,
        cfg,
        .{ .context = &state, .load_fn = testLoader },
        .{ .context = &recorder, .record_fn = RecordingSink.record },
        &writer.writer,
    );
    defer runtime.deinit();
    try runtime.startReload();
    try std.testing.expect(runtime.thread != null);
    // 重复启动不创建第二个线程。
    try runtime.startReload();
    try std.testing.expectEqual(@as(usize, 1), state.loads);
    runtime.stopReload();
    try std.testing.expect(runtime.thread == null);
}

test "内嵌 gateway HTTP 适配：健康检查 200，未知管理路径 404" {
    var state = LoaderState{ .with_channel = true };
    var recorder: RecordingSink = .{};
    var discard_buffer: [64]u8 = undefined;
    var writer = std.Io.Writer.Discarding.init(&discard_buffer);
    var runtime = try runtime_mod.Runtime.init(
        std.testing.io,
        testConfig(),
        .{ .context = &state, .load_fn = testLoader },
        .{ .context = &recorder, .record_fn = RecordingSink.record },
        &writer.writer,
    );
    defer runtime.deinit();

    const gateway_http = @import("gateway_http.zig");
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();

    const health = try gateway_http.handleGateway(a, runtime.gateway, .{ .method = "GET", .path = "/healthz" });
    try std.testing.expectEqual(@as(u16, 200), health.status);
    try std.testing.expect(std.mem.indexOf(u8, health.body.bytes, "\"ok\"") != null);

    const missing = try gateway_http.handleGateway(a, runtime.gateway, .{ .method = "GET", .path = "/api/channel" });
    try std.testing.expectEqual(@as(u16, 404), missing.status);

    const not_allowed = try gateway_http.handleGateway(a, runtime.gateway, .{ .method = "POST", .path = "/v1/chat/completions", .body = "{}", .headers = &.{} });
    try std.testing.expect(not_allowed.status == 401 or not_allowed.status == 404 or not_allowed.status == 400 or not_allowed.status == 402 or not_allowed.status == 429 or not_allowed.status == 503 or not_allowed.status == 502);
    _ = http_serve;
}
