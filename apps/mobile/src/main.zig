//! kymido-mobile：单进程移动端产品。
//!
//! 一个进程、一个监听端口：管理面（model/presets）、Harness（/api/harness/*）
//! 与内嵌 gateway（/v1*、/healthz）全部由同一 HTTP 服务按路径承接。
const std = @import("std");
const http_main = @import("http_main.zig");

pub fn main(init: std.process.Init) !void {
    return http_main.run(init);
}

test {
    _ = @import("http_routing_test.zig");
    _ = @import("gateway_local_gate_test.zig");
    _ = @import("gateway_catalog_test.zig");
    _ = @import("gateway_catalog_sink_test.zig");
    _ = @import("gateway_runtime_test.zig");
}
