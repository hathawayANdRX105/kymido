//! 上下文压缩模块入口：只做阶梯编排与对外重导出。
//!
//! 分层（五阶段压缩，`_sN` 后缀是阶段编号）：
//! - `stage0_budget.zig`        策略层：Options/Thresholds、token 估算、占比、阶段判定
//! - `stage0_checkpoint.zig`    数据层：检查点边界、turn 切点、历史渲染
//! - `stage0_view.zig`          视图层：摘要消息前缀、S1/S2 发送改写入口
//! - `stage1_budget_reduce.zig` 阶段 1：裁剪冗余工具结果（发送视图）
//! - `stage2_snip.zig`          阶段 2：文件读取只留 path+hash（发送视图）
//! - `stage3_microcompact.zig`  阶段 3：较早片段摘要成检查点
//! - `stage4_context_collapse.zig` 阶段 4：文件读取折叠成清单（零模型）
//! - `stage5_auto_compact.zig`  阶段 5：整体重写成交接摘要
//!
//! 不变量：records 永远 append-only 全量保留；S1/S2 只改发送文本，
//! S3~S5 只追加检查点记录（`Part.summary`），不删除任何历史。

const std = @import("std");
const types = @import("core").harness_types;
const Record = types.record.Record;
const Summary = types.record.Summary;
const Control = types.record.Control;
const Model = types.Model;
const budget = @import("stage0_budget.zig");
const view = @import("stage0_view.zig");
const s3 = @import("stage3_microcompact.zig");
const s4 = @import("stage4_context_collapse.zig");
const s5 = @import("stage5_auto_compact.zig");

/// 阶段枚举：阶梯编排与阈值判定共用（不对外暴露实现细节，供本文件与测试）。
const Stage = budget.Stage;

pub const Options = budget.Options;
pub const estimateTokens = budget.estimateTokens;
pub const viewPlan = budget.viewPlan;
pub const addSummaryPrefix = view.addSummaryPrefix;
pub const summaryBoundary = view.summaryBoundary;
pub const viewToolResult = view.viewToolResult;

/// turn 边界调用：按窗口占比逐级升级 S3→S4→S5，写入检查点。
///
/// 阶梯语义：用 `budget.requiredStages` 把当前占比映射成阶段
/// 序列，按序执行；每成功写入一条检查点就重估占比并重新取序列，跌破阈值的
/// 更高阶段自然跳过。S1/S2 是发送视图，由 `viewPlan` 在消息组装时按同一
/// 占比决定，不在本函数内执行（见 requiredStages 里的空分支注释）。
///
/// `incoming_tokens` 是本轮将要追加的 input 的估算 token：它不参与切点计算
/// （切点只按已完成 turn），但必须计入触发占比——否则一条大粘贴输入会在
/// 压缩发生前就越过窗口。
///
/// 写入顺序：检查点追加到当前 turn 的 records 里，随 turn 原子落盘；多条
/// 检查点叠加时以最后一条为准（`checkpoint.lastSummary`），`until` 单调递增。
///
/// 失败语义：返回是否写入过检查点。取消（`Cancelled`）上抛，由 Agent 终止
/// turn；其余错误（摘要失败已转 null；OOM 等）由调用方记录后按原历史继续，
/// 压缩失败不阻塞对话。
pub fn compactIfNeeded(
    allocator: std.mem.Allocator,
    model: *const Model,
    agent: anytype,
    turn_id: u64,
    incoming_tokens: usize,
    options: Options,
    control: Control,
) (std.mem.Allocator.Error || Model.CallError)!bool {
    var compacted = false;
    var ratio = ratioWithIncoming(agent.records.items, incoming_tokens, options);
    // 硬上限 + 改善检测：incoming 单独超过阈值时占比无法下降，若只靠 while(true)
    // 会反复调用模型、无界追加 summary。最多 stage_count 轮，且每轮必须严格降低占比。
    var rounds: usize = 0;
    while (rounds < budget.stage_count) : (rounds += 1) {
        var stage_buffer: [budget.stage_count]Stage = undefined;
        const stages = budget.requiredStages(ratio, options.thresholds, &stage_buffer);
        if (stages.len == 0) break;

        // 每个阶段最多写一条检查点；成功一轮后重估占比、重新取阶段序列。
        var progressed = false;
        for (stages) |stage| {
            switch (stage) {
                // S1/S2 是发送视图：由 viewPlan 在 appendHistory 组装消息时执行。
                .budget_reduce, .snip => {},
                .microcompact => {
                    if (try s3.summarize(allocator, model, agent.records.items, options.keep_tail_turns, control)) |summary| {
                        try appendSummary(allocator, agent, turn_id, summary);
                        compacted = true;
                        progressed = true;
                        break;
                    }
                },
                .context_collapse => {
                    if (try s4.collapse(allocator, agent.records.items)) |summary| {
                        try appendSummary(allocator, agent, turn_id, summary);
                        compacted = true;
                        progressed = true;
                        break;
                    }
                },
                .auto_compact => {
                    if (try s5.rewrite(allocator, model, agent.records.items, control)) |summary| {
                        try appendSummary(allocator, agent, turn_id, summary);
                        compacted = true;
                        progressed = true;
                        break;
                    }
                },
            }
        }
        if (!progressed) break;

        const new_ratio = ratioWithIncoming(agent.records.items, incoming_tokens, options);
        if (new_ratio >= ratio) break; // 写了检查点却没有降低占比：再跑只会重复烧钱。
        ratio = new_ratio;
    }
    return compacted;
}

/// 触发用占比：可见历史 + 待发送 input。input 不进入切点计算。
fn ratioWithIncoming(history: []const Record, incoming_tokens: usize, options: Options) f32 {
    if (options.window_tokens == 0) return 0;
    const used = budget.estimateVisibleTokens(history) + incoming_tokens;
    return @as(f32, @floatFromInt(used)) / @as(f32, @floatFromInt(options.window_tokens));
}

fn appendSummary(allocator: std.mem.Allocator, agent: anytype, turn_id: u64, summary: Summary) std.mem.Allocator.Error!void {
    defer allocator.free(summary.text);
    try agent.append(turn_id, .{ .summary = summary });
}

// ---- 测试 ----

const TestAgent = struct {
    id: u64 = 1,
    allocator: std.mem.Allocator,
    records: std.ArrayList(Record) = .empty,
    next_id: u64 = 1,

    fn append(self: *TestAgent, turn_id: u64, part: types.record.Part) std.mem.Allocator.Error!void {
        const owned = try types.record.deepDupePart(self.allocator, part);
        errdefer types.record.deinitPart(self.allocator, owned);
        const parent_id: ?u64 = if (self.records.items.len == 0) null else self.records.items[self.records.items.len - 1].id;
        try self.records.append(self.allocator, .{ .id = self.next_id, .parent_id = parent_id, .turn_id = turn_id, .part = owned });
        self.next_id += 1;
    }

    fn deinit(self: *TestAgent) void {
        for (self.records.items) |record| types.record.deinitPart(self.allocator, record.part);
        self.records.deinit(self.allocator);
    }
};

const Agent = TestAgent;

const CountingModel = struct {
    /// 调用计数：验证阶梯硬上限。
    calls: usize = 0,

    fn request(context: *anyopaque, allocator: std.mem.Allocator, value: Model.Request) Model.CallError!Model.Response {
        _ = value;
        const self: *CountingModel = @ptrCast(@alignCast(context));
        self.calls += 1;
        return .{ .text = allocator.dupe(u8, "s") catch return error.OutOfMemory };
    }
};

const StubModel = struct {
    reply: []const u8,

    fn request(context: *anyopaque, allocator: std.mem.Allocator, value: Model.Request) Model.CallError!Model.Response {
        _ = value;
        const self: *StubModel = @ptrCast(@alignCast(context));
        return .{ .text = allocator.dupe(u8, self.reply) catch return error.OutOfMemory };
    }
};

test "compactIfNeeded：超阈值写入 S3 检查点" {
    // 3 个 turn，每轮约 500 token；窗口 1200 → 占比 >80%。
    var turn_buffer: [1_000]u8 = undefined;
    @memset(turn_buffer[0..], 'x');

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();

    var turn: u64 = 1;
    while (turn <= 3) : (turn += 1) {
        try agent.append(turn, .{ .input = &turn_buffer });
        try agent.append(turn, .{ .assistant = &turn_buffer });
        try agent.append(turn, .{ .turn_end = .completed });
    }

    var stub = StubModel{ .reply = "compacted summary" };
    const model = Model{ .context = &stub, .request_fn = StubModel.request };

    const compacted = try compactIfNeeded(std.testing.allocator, &model, &agent, 4, 0, .{ .window_tokens = 1_200 }, .{});
    try std.testing.expect(compacted);

    const last = agent.records.items[agent.records.items.len - 1];
    try std.testing.expectEqual(@as(u64, 3), last.part.summary.until);
    try std.testing.expectEqualStrings("compacted summary", last.part.summary.text);
}

test "compactIfNeeded：未超阈值直接返回，不写记录" {
    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    try agent.append(1, .{ .input = "短对话" });
    try agent.append(1, .{ .assistant = "好" });

    var stub = StubModel{ .reply = "unused" };
    const model = Model{ .context = &stub, .request_fn = StubModel.request };

    const before = agent.records.items.len;
    const compacted = try compactIfNeeded(std.testing.allocator, &model, &agent, 2, 0, .{ .window_tokens = 128_000 }, .{});
    try std.testing.expect(!compacted);
    try std.testing.expectEqual(before, agent.records.items.len);
}

test "compactIfNeeded：待发送 input 也计入触发占比" {
    // 历史本身只有 ~100 token；窗口 1_000 → 0.1。待发 input 800 token
    // （3200 字符）推高到 0.9，足以触发 S3。
    var history_buffer: [400]u8 = undefined;
    @memset(history_buffer[0..], 'h');
    const history_text: []const u8 = &history_buffer;
    var input_buffer: [3_200]u8 = undefined;
    @memset(input_buffer[0..], 'i');

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    try agent.append(1, .{ .input = history_text });
    try agent.append(1, .{ .assistant = "ok" });
    try agent.append(1, .{ .turn_end = .completed });
    try agent.append(2, .{ .input = history_text });
    try agent.append(2, .{ .assistant = "ok" });
    try agent.append(2, .{ .turn_end = .completed });
    try agent.append(3, .{ .input = history_text });
    try agent.append(3, .{ .assistant = "ok" });
    try agent.append(3, .{ .turn_end = .completed });

    var stub = StubModel{ .reply = "s" };
    const model = Model{ .context = &stub, .request_fn = StubModel.request };

    const compacted = try compactIfNeeded(std.testing.allocator, &model, &agent, 4, 800, .{ .window_tokens = 1_000 }, .{});
    try std.testing.expect(compacted);
}

test "compactIfNeeded：incoming 单独超阈值时阶梯有界，不无限调用模型" {
    var counting = CountingModel{};
    const model = Model{ .context = &counting, .request_fn = CountingModel.request };

    var agent = Agent{ .id = 1, .allocator = std.testing.allocator };
    defer agent.deinit();
    try agent.append(1, .{ .input = "t1" });
    try agent.append(1, .{ .assistant = "a1" });
    try agent.append(1, .{ .turn_end = .completed });
    try agent.append(2, .{ .input = "t2" });
    try agent.append(2, .{ .assistant = "a2" });
    try agent.append(2, .{ .turn_end = .completed });
    try agent.append(3, .{ .input = "t3" });
    try agent.append(3, .{ .assistant = "a3" });
    try agent.append(3, .{ .turn_end = .completed });

    // incoming 单独就超过 auto_compact 阈值：压缩无法降低它，必须有限退出。
    _ = try compactIfNeeded(std.testing.allocator, &model, &agent, 4, 1_000, .{ .window_tokens = 1_000 }, .{});
    try std.testing.expect(counting.calls <= 5);
}

test "S4 文件清单折叠：零模型阶段保留用户指令与文件清单" {
    const a = std.testing.allocator;
    const file_a = try a.alloc(u8, 30_000);
    defer a.free(file_a);
    @memset(file_a, 'x');
    const file_b = try a.alloc(u8, 30_000);
    defer a.free(file_b);
    @memset(file_b, 'y');
    const filler = try a.alloc(u8, 20_000);
    defer a.free(filler);
    @memset(filler, 'z');

    var agent = Agent{ .id = 1, .allocator = a };
    defer agent.deinit();
    // 只有 2 个 turn：S3 没有可摘要的切点；含 read 工具结果且窗口占比 > 90% → S4 折叠。
    try agent.append(1, .{ .input = "读两个文件" });
    try agent.append(1, .{ .tool_call = .{ .id = "r1", .name = "read", .arguments = "{\"path\":\"a.txt\"}" } });
    try agent.append(1, .{ .tool_result = .{ .call_id = "r1", .output = file_a, .failed = false } });
    try agent.append(1, .{ .tool_call = .{ .id = "r2", .name = "read", .arguments = "{\"path\":\"b.txt\"}" } });
    try agent.append(1, .{ .tool_result = .{ .call_id = "r2", .output = file_b, .failed = false } });
    try agent.append(1, .{ .turn_end = .completed });
    try agent.append(2, .{ .input = filler });
    try agent.append(2, .{ .assistant = "好的" });
    try agent.append(2, .{ .turn_end = .completed });

    var counting = CountingModel{};
    const model = Model{ .context = &counting, .request_fn = CountingModel.request };

    const options = Options{ .window_tokens = 20_000 };
    const compacted = try compactIfNeeded(a, &model, &agent, 3, 0, options, .{});
    try std.testing.expect(compacted);
    // S4 零模型：不应调用模型摘要。
    try std.testing.expectEqual(@as(usize, 0), counting.calls);

    const last = agent.records.items[agent.records.items.len - 1];
    try std.testing.expect(std.mem.indexOf(u8, last.part.summary.text, "File inventory") != null);
    try std.testing.expect(std.mem.indexOf(u8, last.part.summary.text, "读两个文件") != null);
    try std.testing.expect(std.mem.indexOf(u8, last.part.summary.text, "a.txt") != null);
    try std.testing.expect(std.mem.indexOf(u8, last.part.summary.text, "b.txt") != null);
}
