//! 模型请求能力（g1）：OpenAI 兼容请求编码、SSE 解析与内嵌 gateway 分发。
pub const inference = @import("inference.zig");
pub const OpenAiModel = inference.OpenAiModel;
pub const OpenAiConfig = inference.OpenAiConfig;
pub const Gateway = inference.Gateway;
pub const sse = @import("sse.zig");
pub const messages = @import("messages.zig");

test {
    _ = inference;
}
