//! 通过真实 Scheduler 验证 read 的版本输出能驱动 write。

const std = @import("std");
const harness_runtime = @import("harness_runtime");
const harness_storage = @import("harness_storage");
const harness_tools = @import("harness_tools");
const core = @import("core");
const Model = core.harness_types.Model;
const Scheduler = harness_runtime.Scheduler;
const Storage = harness_storage.Storage;
const tool = harness_tools;

const ToolCycleModel = struct {
    step: usize = 0,

    fn request(context: *anyopaque, allocator: std.mem.Allocator, value: Model.Request) Model.CallError!Model.Response {
        const self: *ToolCycleModel = @ptrCast(@alignCast(context));
        defer self.step += 1;

        if (self.step == 0) {
            const calls = [_]tool.Tool.Call{.{ .id = "read", .name = "read", .arguments = "{\"path\":\"note.txt\",\"start_line\":2}" }};
            return (Model.Response{ .text = "", .tool_calls = &calls }).deepDupe(allocator) catch return error.OutOfMemory;
        }
        if (self.step == 1) {
            var output: ?[]const u8 = null;
            for (value.history) |record| switch (record.part) {
                .tool_result => |result| if (std.mem.eql(u8, result.call_id, "read")) {
                    if (result.failed) return error.Failed;
                    output = result.output;
                },
                else => {},
            };
            const read_output = output orelse return error.Failed;
            const hash_start = "file_hash: ".len;
            if (read_output.len < hash_start + 64) return error.Failed;
            const arguments = std.fmt.allocPrint(allocator, "{{\"path\":\"note.txt\",\"start_line\":2,\"content\":\"changed\",\"expected_hash\":\"{s}\"}}", .{read_output[hash_start .. hash_start + 64]}) catch return error.OutOfMemory;
            defer allocator.free(arguments);
            const calls = [_]tool.Tool.Call{.{ .id = "write", .name = "write", .arguments = arguments }};
            return (Model.Response{ .text = "", .tool_calls = &calls }).deepDupe(allocator) catch return error.OutOfMemory;
        }

        if (self.step == 2) {
            for (value.history) |record| switch (record.part) {
                .tool_result => |result| if (std.mem.eql(u8, result.call_id, "write") and result.failed) return error.Failed,
                else => {},
            };
            const calls = [_]tool.Tool.Call{.{ .id = "complete", .name = "complete_task", .arguments = "{}" }};
            return (Model.Response{ .text = "changed line two with expected hash", .tool_calls = &calls }).deepDupe(allocator) catch return error.OutOfMemory;
        }

        return (Model.Response{ .text = "done" }).deepDupe(allocator) catch return error.OutOfMemory;
    }
};

test "Harness 会话先 read 再用返回 hash 调用 write" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    const process_cwd = try std.process.currentPathAlloc(std.testing.io, std.testing.allocator);
    defer std.testing.allocator.free(process_cwd);
    const cwd = try std.fs.path.resolveAlloc(std.testing.allocator, &.{ process_cwd, std.testing.TmpDir.parent_dir_path, &tmp.sub_path });
    defer std.testing.allocator.free(cwd);
    try tmp.dir.writeFile(std.testing.io, .{ .sub_path = "note.txt", .data = "before\r\nold\r\nafter\r\n" });

    const path = try std.fs.path.join(std.testing.allocator, &.{ cwd, "sessions.db" });
    defer std.testing.allocator.free(path);
    var storage = try Storage.open(std.testing.allocator, std.testing.io, path);
    defer storage.deinit();
    var scripted = ToolCycleModel{};
    const model: Model = .{ .context = &scripted, .request_fn = ToolCycleModel.request };
    var scheduler = Scheduler.init(std.testing.allocator, std.testing.io, &storage, &model, tool.registry);
    defer scheduler.deinit();

    const agent_id = try scheduler.create();
    try scheduler.setCwd(agent_id, cwd);
    const turn = try scheduler.runTurn(agent_id, "change line two", .{}, .{});
    try std.testing.expect(turn.reason == .completed);
    const contents = try tmp.dir.readFileAlloc(std.testing.io, "note.txt", std.testing.allocator, .unlimited);
    defer std.testing.allocator.free(contents);
    try std.testing.expectEqualStrings("before\r\nchanged\r\nafter\r\n", contents);
}
