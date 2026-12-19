//! 管理面 HTTP 边界，只借用产品已初始化的存储与路由。
const transport = @import("transport.zig");

// ── 管线 ─────────────────────────────────────────────
pub const pipeline = @import("pipeline.zig");

// ── 传输 ─────────────────────────────────────────────
pub const Options = transport.Options;
pub const serve = transport.serve;
pub const handleAdmin = transport.handleAdmin;
