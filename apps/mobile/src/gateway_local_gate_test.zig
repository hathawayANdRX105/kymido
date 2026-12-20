const std = @import("std");

test "LocalAuthGate 注入本地 root 身份与默认分组" {
    const local_gate = @import("gateway_local_gate.zig");
    const gateway_core = @import("gateway_core");
    const gateway_gate = @import("gateway_gate");

    const a = std.testing.allocator;
    var ctx = gateway_gate.GateCtx.init(a, .{
        .method = "POST",
        .path = "/v1/chat/completions",
        .headers = &.{},
        .body = .{ .in_memory = "{}" },
        .client_ip = "127.0.0.1",
        .request_id = @splat('0'),
        .inbound_protocol = gateway_core.ProtocolKind.openai,
    });
    defer ctx.deinit();

    var gate: local_gate.LocalAuthGate = .{};
    try std.testing.expectEqualStrings("local-auth", gate.name());
    try std.testing.expect(try gate.check(&ctx) == null);
    const token = ctx.token orelse return error.MissingToken;
    try std.testing.expectEqualStrings("local", token.id);
    try std.testing.expectEqualStrings("local", token.user_key);
    try std.testing.expectEqualStrings(gateway_core.gate.pricing_baseline_group, token.group);
    try std.testing.expect(token.enabled);
    try std.testing.expect(token.allowed_models == null);

    // 通过 Gate 适配后走同一检查。
    var ctx2 = gateway_gate.GateCtx.init(a, .{
        .method = "POST",
        .path = "/v1/chat/completions",
        .headers = &.{},
        .body = .{ .in_memory = "{}" },
        .client_ip = "127.0.0.1",
        .request_id = @splat('0'),
        .inbound_protocol = gateway_core.ProtocolKind.openai,
    });
    defer ctx2.deinit();
    const adapted = gateway_gate.Gate.from(local_gate.LocalAuthGate, &gate);
    try std.testing.expect(try adapted.check(&ctx2) == null);
    try std.testing.expect(ctx2.token != null);
}
