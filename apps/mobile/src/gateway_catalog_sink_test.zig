const std = @import("std");

const catalog_mod = @import("gateway_catalog.zig");
const UsageEvent = catalog_mod.UsageEvent;

fn sampleEvent(allocator: std.mem.Allocator, model: []const u8) !UsageEvent {
    return .{
        .token_key = try allocator.dupe(u8, "tok"),
        .user_key = try allocator.dupe(u8, "local"),
        .channel_key = try allocator.dupe(u8, "1"),
        .route_unit_key = try allocator.dupe(u8, "unit"),
        .public_model = try allocator.dupe(u8, model),
        .upstream_model = try allocator.dupe(u8, model),
        .prompt_tokens = 10,
        .completion_tokens = 5,
        .cached_tokens = 0,
        .is_stream = true,
        .first_token_ms = 10,
        .duration_ms = 50,
        .cost = 1234,
        .status_code = 200,
        .error_message = null,
        .finish_reason = try allocator.dupe(u8, "stop"),
    };
}

const CountingRecorder = struct {
    count: usize = 0,
    attempts: usize = 0,
    last_model: [32]u8 = @splat(0),
    last_len: usize = 0,
    always_fail: bool = false,

    fn record(context: *anyopaque, event: *const UsageEvent) anyerror!void {
        const self: *CountingRecorder = @ptrCast(@alignCast(context));
        self.attempts += 1;
        if (self.always_fail) return error.Failed;
        self.count += 1;
        self.last_len = @min(event.public_model.len, self.last_model.len);
        @memcpy(self.last_model[0..self.last_len], event.public_model[0..self.last_len]);
    }
};

test "UsageSink 深拷贝事件并按顺序交给 Recorder" {
    const a = std.testing.allocator;
    const io = std.testing.io;

    var recorder: CountingRecorder = .{};
    var sink: catalog_mod.UsageSink = undefined;
    try sink.init(a, io, .{ .context = &recorder, .record_fn = CountingRecorder.record }, 8);
    defer sink.deinit();

    for (0..3) |index| {
        var event = try sampleEvent(a, if (index % 2 == 0) "gpt-a" else "gpt-b");
        sink.submit(&event);
        // submit 已深拷贝：调用方立刻释放原事件也安全。
        event.deinit(a);
    }
    sink.flush();

    try std.testing.expectEqual(@as(usize, 3), recorder.count);
    try std.testing.expectEqualStrings("gpt-a", recorder.last_model[0..recorder.last_len]);
    try std.testing.expectEqual(@as(u64, 0), sink.droppedCount());
}

const BlockingRecorder = struct {
    entered: std.atomic.Value(bool) = .init(false),
    release: std.atomic.Value(bool) = .init(false),
    count: usize = 0,

    fn record(context: *anyopaque, _: *const UsageEvent) anyerror!void {
        const self: *BlockingRecorder = @ptrCast(@alignCast(context));
        self.entered.store(true, .release);
        while (!self.release.load(.acquire)) {
            std.Io.sleep(std.testing.io, .fromMilliseconds(1), .awake) catch {};
        }
        self.count += 1;
    }
};

test "UsageSink 队列满时丢弃并计数" {
    const a = std.testing.allocator;
    const io = std.testing.io;

    var recorder: BlockingRecorder = .{};
    var sink: catalog_mod.UsageSink = undefined;
    try sink.init(a, io, .{ .context = &recorder, .record_fn = BlockingRecorder.record }, 1);
    defer sink.deinit();

    // 第 1 个事件被 worker 取走并阻塞在 Recorder 中；第 2 个占满容量 1 的队列；
    // 第 3 个必然因队列满被丢弃。
    var first = try sampleEvent(a, "gpt-a");
    sink.submit(&first);
    first.deinit(a);
    while (!recorder.entered.load(.acquire)) {
        std.Io.sleep(io, .fromMilliseconds(1), .awake) catch {};
    }
    var second = try sampleEvent(a, "gpt-b");
    sink.submit(&second);
    second.deinit(a);
    var third = try sampleEvent(a, "gpt-c");
    sink.submit(&third);
    third.deinit(a);
    try std.testing.expectEqual(@as(u64, 1), sink.droppedCount());

    recorder.release.store(true, .release);
    sink.flush();
    try std.testing.expectEqual(@as(usize, 2), recorder.count);
}

test "UsageSink 对 Recorder 失败做有限重试后丢弃" {
    const a = std.testing.allocator;
    const io = std.testing.io;

    var recorder: CountingRecorder = .{ .always_fail = true };
    var sink: catalog_mod.UsageSink = undefined;
    try sink.init(a, io, .{ .context = &recorder, .record_fn = CountingRecorder.record }, 4);
    defer sink.deinit();

    var event = try sampleEvent(a, "gpt-a");
    sink.submit(&event);
    event.deinit(a);
    sink.flush();
    // 失败不会计入成功数；最多尝试 max_post_attempts 次。
    try std.testing.expectEqual(@as(usize, 0), recorder.count);
    try std.testing.expectEqual(@as(usize, catalog_mod.max_post_attempts), recorder.attempts);
}
