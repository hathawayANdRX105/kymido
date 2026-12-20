//! 一次嵌入 turn：单个缓冲事件限制内存并给 worker 反压。
//!
//! 事件形状与尝试语义见 event.zig：边界从 response_start 跟踪当前尝试 id，
//! text/reasoning/final 增量都带上它；response_reset 只透传，清理由视图层负责。
const std = @import("std");
const dto = @import("dto.zig");
const harness_runtime = @import("harness_runtime");
const Runtime = @import("runtime.zig").Runtime;
const parseSessionId = @import("runtime.zig").parseSessionId;
const event = @import("event.zig");

pub const PromptStream = struct {
    runtime: *Runtime,
    prepared: harness_runtime.PreparedTurn,
    text: []u8,
    worker: ?std.Thread = null,
    mutex: std.Io.Mutex = .init,
    changed: std.Io.Condition = .init,
    pending: ?[]u8 = null,
    current: ?[]u8 = null,
    finished: bool = false,
    closing: bool = false,
    cancel_requested: bool = false,
    failure: ?anyerror = null,
    /// 当前模型尝试 id（response_start 递增）；push 持锁写入，onDelta 读取。
    attempt: std.atomic.Value(u32) = .init(0),

    pub fn create(runtime: *Runtime, session_id: []const u8, cwd: ?[]const u8, text: []const u8, model: []const u8, thinking: []const u8, context_window: i64) !*PromptStream {
        const allocator = runtime.allocator;
        const id = try parseSessionId(session_id);
        const self = try allocator.create(PromptStream);
        errdefer allocator.destroy(self);
        const owned_text = try allocator.dupe(u8, text);
        errdefer allocator.free(owned_text);
        runtime.mutex.lockUncancelable(runtime.io);
        defer runtime.mutex.unlock(runtime.io);
        // 只拒绝同一会话的第二个流；不同会话互不影响。
        if (runtime.streams.contains(id)) return error.Busy;
        var prepared = try runtime.host.prepareTurn(id, cwd, model, thinking, context_window);
        errdefer runtime.host.abortPrepared(&prepared);
        self.* = .{ .runtime = runtime, .prepared = prepared, .text = owned_text };
        try runtime.streams.put(allocator, id, self);
        errdefer _ = runtime.streams.remove(id);
        self.worker = try std.Thread.spawn(.{}, run, .{self});
        return self;
    }

    pub fn deinit(self: *PromptStream) void {
        const runtime = self.runtime;
        self.mutex.lockUncancelable(runtime.io);
        self.closing = true;
        self.changed.broadcast(runtime.io);
        self.mutex.unlock(runtime.io);
        _ = runtime.host.cancel(self.prepared.id) catch false;
        if (self.worker) |worker| worker.join();

        runtime.mutex.lockUncancelable(runtime.io);
        _ = runtime.streams.remove(self.prepared.id);
        runtime.mutex.unlock(runtime.io);

        if (self.pending) |line| runtime.allocator.free(line);
        if (self.current) |line| runtime.allocator.free(line);
        runtime.allocator.free(self.text);
        runtime.allocator.destroy(self);
    }

    pub fn requestCancel(self: *PromptStream) void {
        self.mutex.lockUncancelable(self.runtime.io);
        self.cancel_requested = true;
        if (self.pending) |line| self.runtime.allocator.free(line);
        self.pending = null;
        self.changed.broadcast(self.runtime.io);
        self.mutex.unlock(self.runtime.io);
    }

    pub fn next(self: *PromptStream) !?[]const u8 {
        self.mutex.lockUncancelable(self.runtime.io);
        defer self.mutex.unlock(self.runtime.io);
        if (self.current) |line| self.runtime.allocator.free(line);
        self.current = null;
        while (self.pending == null and !self.finished and !self.closing)
            self.changed.waitUncancelable(self.runtime.io, &self.mutex);
        if (self.pending) |line| {
            self.current = line;
            self.pending = null;
            self.changed.broadcast(self.runtime.io);
            return line;
        }
        if (self.failure) |failure| return failure;
        return null;
    }

    fn push(self: *PromptStream, value: dto.HarnessStreamEvent) void {
        const encoded = event.encode(self.runtime.allocator, value) catch |err| {
            self.mutex.lockUncancelable(self.runtime.io);
            self.failure = err;
            self.mutex.unlock(self.runtime.io);
            _ = self.runtime.host.cancel(self.prepared.id) catch false;
            return;
        };
        self.mutex.lockUncancelable(self.runtime.io);
        defer self.mutex.unlock(self.runtime.io);
        const terminal = std.meta.activeTag(value) == .done;
        while (self.pending != null and !self.closing and !(self.cancel_requested and terminal))
            self.changed.waitUncancelable(self.runtime.io, &self.mutex);
        if (self.closing or (self.cancel_requested and !terminal)) {
            self.runtime.allocator.free(encoded);
            return;
        }
        if (terminal and self.pending != null) {
            self.runtime.allocator.free(self.pending.?);
            self.pending = null;
        }
        self.pending = encoded;
        self.changed.broadcast(self.runtime.io);
    }

    fn run(self: *PromptStream) void {
        defer {
            self.mutex.lockUncancelable(self.runtime.io);
            self.finished = true;
            self.changed.broadcast(self.runtime.io);
            self.mutex.unlock(self.runtime.io);
        }
        const turn = self.runtime.host.runPrepared(&self.prepared, self.text, .{
            .model = .{ .context = self, .onDelta = onDelta },
            .tool = .{ .context = self, .onEvent = onTool },
        }) catch |err| {
            self.push(.{ .@"error" = .{ .message = @errorName(err) } });
            self.push(.{ .done = .{ .stop_reason = "failed" } });
            return;
        };
        if (event.stopError(turn.reason)) |message| self.push(.{ .@"error" = .{ .message = message } });
        // final_missing 是完成握手/最终报告纠正耗尽：不是成功也不是 refusal。
        self.push(.{ .done = .{ .stop_reason = event.stopWire(turn.reason) } });
    }

    fn onDelta(context: *anyopaque, delta: harness_runtime.Model.Delta) void {
        const self: *PromptStream = @ptrCast(@alignCast(context));
        switch (delta) {
            .text => |text| self.push(.{ .text = .{ .text = text, .attempt_id = self.attempt.load(.monotonic) } }),
            .reasoning => |text| self.push(.{ .reasoning = .{ .text = text, .attempt_id = self.attempt.load(.monotonic) } }),
            .final => |text| self.push(.{ .final = .{ .text = text, .attempt_id = self.attempt.load(.monotonic) } }),
            .response_start => |id| {
                self.attempt.store(id, .monotonic);
                self.push(.{ .response_start = .{ .attempt_id = id } });
            },
            .response_reset => |id| self.push(.{ .response_reset = .{ .attempt_id = id } }),
        }
    }

    fn onTool(context: *anyopaque, value: harness_runtime.ToolEvent) void {
        const self: *PromptStream = @ptrCast(@alignCast(context));
        switch (value) {
            .call => |call| {
                const title = std.fmt.allocPrint(self.runtime.allocator, "{s} {s}", .{ call.name, event.previewArg(call.arguments) }) catch {
                    _ = self.runtime.host.cancel(self.prepared.id) catch false;
                    return;
                };
                defer self.runtime.allocator.free(title);
                // name 保留真实工具名；kind 只是展示类别（complete_task -> completion）。
                const kind = event.toolKind(call.name);
                self.push(.{ .tool_start = .{ .id = call.id, .name = call.name, .kind = kind, .title = title, .input = call.arguments } });
            },
            .result => |result| self.push(.{ .tool_end = .{ .id = result.call_id, .status = if (result.failed) "failed" else "completed", .output = result.output } }),
        }
    }
};
