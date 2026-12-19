//! 上下文压缩策略参数：窗口大小、尾部保留轮数、阈值组。
const std = @import("std");

pub const chars_per_token: usize = 4;

/// 五个压缩阶段，按阈值从低到高。
pub const Stage = enum { budget_reduce, snip, microcompact, context_collapse, auto_compact };
pub const stage_count: usize = 5;

/// 各阶段的窗口占比阈值（60/70/80/90/95%）。
pub const Thresholds = struct {
    budget_reduce: f32 = 0.60,
    snip: f32 = 0.70,
    microcompact: f32 = 0.80,
    context_collapse: f32 = 0.90,
    auto_compact: f32 = 0.95,
};

pub const Options = struct {
    /// 模型上下文窗口（token）。粗估值，真实计数接入 usage 后替换。
    window_tokens: usize = 128_000,
    /// S3 保留的尾部 turn 数。
    keep_tail_turns: usize = 2,
    thresholds: Thresholds = .{},

    pub const initial: Options = .{};
};

/// S1/S2 的启用状态（由当前可见历史的窗口占比决定）。
pub const ViewPlan = struct {
    budget_reduce: bool = false,
    snip: bool = false,
};
