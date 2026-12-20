//! 模型请求契约：Agent 与模型实现之间的唯一接口（不包含任何 HTTP/SSE 实现）。
const std = @import("std");
const Tool = @import("tool_contract.zig").Tool;
const Record = @import("record.zig").Record;
const ContextOptions = @import("context_options.zig").Options;

pub const Model = struct {
    context: *anyopaque,
    request_fn: *const fn (context: *anyopaque, allocator: std.mem.Allocator, request: Request) CallError!Response,

    /// 一次增量输出。字符串只在回调期间有效，要保留必须自己 copy。
    /// response_start / response_reset 携带 turn 内单调的尝试 id：
    /// start 由 Agent 在每次模型尝试前发出，reset 标识失败/被拒的尝试，
    /// 边界层据此丢弃该尝试的临时 text/reasoning/final。
    /// 原生适配器只发 text/reasoning；final 由 Agent 的上报阶段改写产生。
    pub const Delta = union(enum) {
        text: []const u8,
        reasoning: []const u8,
        /// 最终报告增量（与落盘的 Part.final 对应）。
        final: []const u8,
        /// 新尝试开始。
        response_start: u32,
        /// 尝试失败/被拒：临时增量作废。
        response_reset: u32,
    };

    /// 增量输出的消费者（ACP 写帧、CLI 打印、测试收集）。
    /// 回调不能失败：写失败自己记标志，由调用方在请求结束后统一处理。
    pub const Sink = struct {
        context: *anyopaque,
        onDelta: *const fn (context: *anyopaque, delta: Delta) void,

        pub fn emit(self: Sink, delta: Delta) void {
            self.onDelta(self.context, delta);
        }
    };

    pub const Request = struct {
        history: []const Record,
        system: []const u8,
        tools: []const Tool,
        /// 运行时协议纠正，不伪造持久化用户输入。
        reminder: ?[]const u8 = null,
        /// 可选：边收边通知增量。为 null 时行为与非流式完全一致。
        /// Agent 的循环不关心它——流式是观察，不是控制流。
        sink: ?Sink = null,
        /// 可选：取消标志。读流时每个分片检查一次，置位就断开返回 Cancelled。
        cancel: ?*const std.atomic.Value(bool) = null,
        /// 压缩策略参数（窗口/阈值）；默认值即可，测试注入小窗口验证 S1/S2。
        context_options: ContextOptions = .initial,
        /// 可选：本轮覆盖进程默认的模型端点与思考程度。
        request_config: ?RequestConfig = null,
    };
    pub const Response = struct {
        text: []const u8,
        /// 思维链（reasoning_content 或 reasoning）。只展示与落盘，不回传。
        /// 内存由调用方 allocator 拥有，用完调用 deinit。
        reasoning: ?[]const u8 = null,
        tool_calls: []const Tool.Call = &.{},

        /// 释放 text / reasoning / tool_calls 及其字段。调用方 allocator 必须与 request 时一致。
        pub fn deinit(self: Response, allocator: std.mem.Allocator) void {
            allocator.free(self.text);
            if (self.reasoning) |reasoning| allocator.free(reasoning);
            for (self.tool_calls) |call| {
                allocator.free(call.id);
                allocator.free(call.name);
                allocator.free(call.arguments);
            }
            allocator.free(self.tool_calls);
        }

        /// 借用内存可能在下一次请求即失效。用它把响应复制成 `allocator` 拥有的
        /// 副本，测试替身也按同一契约交回堆上结果。
        pub fn deepDupe(self: Response, allocator: std.mem.Allocator) !Response {
            const text = try allocator.dupe(u8, self.text);
            errdefer allocator.free(text);

            const reasoning = if (self.reasoning) |r| try allocator.dupe(u8, r) else null;
            errdefer if (reasoning) |r| allocator.free(r);

            const calls = try allocator.alloc(Tool.Call, self.tool_calls.len);
            var filled: usize = 0;
            errdefer {
                for (calls[0..filled]) |call| {
                    allocator.free(call.id);
                    allocator.free(call.name);
                    allocator.free(call.arguments);
                }
                allocator.free(calls);
            }
            for (self.tool_calls, 0..) |call, i| {
                const id = try allocator.dupe(u8, call.id);
                errdefer allocator.free(id);
                const name = try allocator.dupe(u8, call.name);
                errdefer allocator.free(name);
                const arguments = try allocator.dupe(u8, call.arguments);
                calls[i] = .{ .id = id, .name = name, .arguments = arguments };
                filled = i + 1;
            }

            return .{ .text = text, .reasoning = reasoning, .tool_calls = calls };
        }
    };
    /// 上游失败的 typed 分类。Agent 只对 transient 一组有界重试：
    /// IncompleteStream（EOF 无 [DONE]）、ReadFailed（读/重置/超时）、
    /// Truncated（finish_reason=length）。Cancelled/OOM/Failed 永不静默重试。
    pub const CallError = error{ OutOfMemory, Failed, Cancelled, IncompleteStream, ReadFailed, ResponseReset, Timeout, Truncated, AuthenticationFailed, UpstreamUnavailable };

    pub fn request(self: *const Model, allocator: std.mem.Allocator, value: Request) CallError!Response {
        return self.request_fn(self.context, allocator, value);
    }
};

/// 每个 turn 的模型会话：工厂创建后由 runtime 持有，turn 结束时 deinit。
/// 运行时只依赖这一层接口，不直接依赖 gateway 或模型管理实现。
pub const ModelSession = struct {
    context: *anyopaque,
    model: Model,
    cancel_fn: *const fn (context: *anyopaque) void,
    deinit_fn: *const fn (context: *anyopaque) void,

    pub fn cancel(self: ModelSession) void {
        self.cancel_fn(self.context);
    }
    pub fn deinit(self: ModelSession) void {
        self.deinit_fn(self.context);
    }
};

/// 模型会话工厂：由产品在启动时注入实现（g2-model），runtime 只按 per-turn
/// RequestConfig 创建会话，不关心渠道、combo 或 gateway。
pub const ModelFactory = struct {
    context: *anyopaque = undefined,
    create_fn: ?*const fn (context: *anyopaque, allocator: std.mem.Allocator, io: std.Io, config: RequestConfig) anyerror!ModelSession = null,

    pub fn create(self: ModelFactory, allocator: std.mem.Allocator, io: std.Io, config: RequestConfig) !ModelSession {
        const f = self.create_fn orelse return error.ModelRequired;
        return f(self.context, allocator, io, config);
    }
};

/// 思考程度：off 不发字段；其余原样作为 OpenAI 兼容的 reasoning_effort。
pub const Thinking = enum {
    off,
    low,
    medium,
    high,
    xhigh,
    max,
    ultra,

    pub fn parse(text: []const u8) ?Thinking {
        return std.meta.stringToEnum(Thinking, text);
    }

    pub fn wire(self: Thinking) ?[]const u8 {
        return if (self == .off) null else @tagName(self);
    }
};

/// 单次请求的模型覆盖：字段为 null 时回落到进程配置。
/// 由运行时按 turn 的模型选择构造并传入；这里不持久化任何密钥。
pub const RequestConfig = struct {
    base_url: ?[]const u8 = null,
    api_key: ?[]const u8 = null,
    model: ?[]const u8 = null,
    context_window: ?u32 = null,
    output_max: u32 = 0,
    supports_vision: bool = false,
    thinking: Thinking = .off,
    headers: []const std.http.Header = &.{},
};
