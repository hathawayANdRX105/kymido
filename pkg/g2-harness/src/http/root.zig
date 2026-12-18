//! 嵌入式 Harness HTTP 适配边界，持久化与运行规则由 mi-harness 提供。
pub const runtime = @import("runtime.zig");
pub const Runtime = runtime.Runtime;
pub const mi = runtime.mi;
pub const parseSessionId = runtime.parseSessionId;
pub const PromptStream = @import("stream.zig").PromptStream;
pub const event = @import("event.zig");
