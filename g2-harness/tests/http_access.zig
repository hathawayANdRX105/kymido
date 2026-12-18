const std = @import("std");
const harness_extension = @import("harness_extension");
const route = @import("route");

test "Harness 路由表统一要求登录身份" {
    for (harness_extension.routes) |item| try std.testing.expectEqual(route.access.user, item.meta);
}
