//! 内嵌 gateway 宿主的公开入口。
//!
//! `gateway_assembly` 仍是唯一 facade；本模块只负责同进程组合：目录加载器、
//! `GatewayBuilder` 装配和 HTTP 响应投影。单进程形态不再有独立 gateway 进程与
//! 控制面 HTTP。

const std = @import("std");

pub const Config = @import("env.zig").Config;
pub const Gateway = @import("gateway_assembly").Gateway;
pub const UsageEvent = @import("gateway_assembly").UsageEvent;

pub const Runtime = @import("runtime.zig").Runtime;
pub const CatalogLoader = @import("runtime.zig").CatalogLoader;
pub const assemble = @import("runtime.zig").assemble;
pub const catalog = @import("catalog.zig");
pub const Catalog = catalog.Catalog;
pub const UsageSink = catalog.UsageSink;
pub const Recorder = catalog.Recorder;
pub const GatewayHandler = @import("http.zig").GatewayHandler;
pub const handleGateway = @import("http.zig").handleGateway;

test {
    std.testing.refAllDecls(@This());
}
