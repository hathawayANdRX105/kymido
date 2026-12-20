//! 嵌入 Harness 的 HTTP 生命周期：领域状态与持久化归 g2-harness-runtime。
const std = @import("std");
pub const harness_runtime = @import("harness_runtime");
const PromptStream = @import("stream.zig").PromptStream;

pub const Runtime = struct {
    allocator: std.mem.Allocator,
    io: std.Io,
    host: *harness_runtime.Runtime,
    owner_key: []const u8,
    mutex: std.Io.Mutex = .init,
    /// 会话 id → 正在运行的 prompt 流；同一会话同一时间最多一个。
    streams: std.AutoHashMapUnmanaged(u64, *PromptStream) = .empty,

    pub fn init(allocator: std.mem.Allocator, io: std.Io, config: harness_runtime.Config, owner_key: []const u8) !Runtime {
        return .{ .allocator = allocator, .io = io, .host = try harness_runtime.Runtime.init(allocator, io, config), .owner_key = owner_key };
    }

    pub fn deinit(self: *Runtime) void {
        // 逐个取出一条流交给它自己收尾（deinit 会先取消再 join worker）。
        while (true) {
            self.mutex.lockUncancelable(self.io);
            var keys = self.streams.keyIterator();
            const id: ?u64 = if (keys.next()) |key| key.* else null;
            self.mutex.unlock(self.io);
            const session = id orelse break;

            self.mutex.lockUncancelable(self.io);
            const stream = self.streams.get(session);
            self.mutex.unlock(self.io);
            if (stream) |value| value.deinit();
        }
        self.streams.deinit(self.allocator);
        self.host.deinit();
    }

    pub fn cancel(self: *Runtime, session_id: []const u8) !void {
        self.mutex.lockUncancelable(self.io);
        defer self.mutex.unlock(self.io);
        const id = try parseSessionId(session_id);
        const stream = self.streams.get(id) orelse return;
        if (try self.host.cancel(id)) stream.requestCancel();
    }
};

pub fn parseSessionId(text: []const u8) error{UnknownSession}!u64 {
    const id = std.fmt.parseInt(u64, text, 10) catch return error.UnknownSession;
    if (id == 0) return error.UnknownSession;
    return id;
}
