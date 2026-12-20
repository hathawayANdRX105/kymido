const std = @import("std");

test "isGatewayPath 只把数据面路径交给内嵌 gateway" {
    const http_main = @import("http_main.zig");
    try std.testing.expect(http_main.isGatewayPath("/healthz"));
    try std.testing.expect(http_main.isGatewayPath("/v1"));
    try std.testing.expect(http_main.isGatewayPath("/v1/chat/completions"));
    try std.testing.expect(http_main.isGatewayPath("/v1beta/models/gemini:generateContent"));
    try std.testing.expect(!http_main.isGatewayPath("/api/channel"));
    try std.testing.expect(!http_main.isGatewayPath("/api/harness/prompt"));
    try std.testing.expect(!http_main.isGatewayPath("/v10"));
    try std.testing.expect(!http_main.isGatewayPath("/"));
}
