//! 嵌入式 Harness HTTP 适配边界，持久化与运行规则由 g2-harness-runtime 提供。
pub const runtime = @import("runtime.zig");
pub const Runtime = runtime.Runtime;
pub const parseSessionId = runtime.parseSessionId;
pub const PromptStream = @import("stream.zig").PromptStream;
pub const event = @import("event.zig");
pub const extension = @import("extension.zig");
pub const routes = extension.routes;

test {
    _ = @import("extension_test.zig");
}
test {
    _ = @import("views.zig");
    _ = @import("event.zig");
}
