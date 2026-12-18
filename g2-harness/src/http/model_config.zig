//! Harness DTO 投影：profile 校验、合并与持久化归 mi-harness。
const std = @import("std");
const route = @import("route");
const dto = @import("dto");
const access = @import("access.zig");

pub fn handleList(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const catalog = runtime.host.listModels(a) catch |err| return access.failure(a, err);
    const channels = try a.alloc(dto.HarnessChannelView, catalog.profiles.len);
    for (catalog.profiles, channels) |profile, *channel| {
        const models = try a.alloc(dto.HarnessModelView, profile.models.len);
        for (profile.models, models) |model, *view| view.* = .{
            .model = model.model,
            .alias = model.alias,
            .context_window = model.context_window,
            .output_max = model.output_max,
            .efforts = model.efforts,
            .supports_text = model.supports_text,
            .supports_vision = model.supports_vision,
            .configured = model.configured,
        };
        channel.* = .{
            .key = profile.key,
            .name = profile.name,
            .icon = profile.icon,
            .channel_type = profile.channel_type,
            .base_url = profile.base_url,
            .models = models,
            .key_count = profile.key_count,
            .headers = profile.headers,
        };
    }
    return .{ .status = 200, .content_type = "application/json", .body = try route.jsonify(a, dto.HarnessModelsView{
        .channels = channels,
        .selected = .{ .channel_key = catalog.selected.profile_key, .model = catalog.selected.model, .thinking = catalog.selected.thinking },
    }) };
}

pub fn handleSave(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessModelSaveRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    runtime.host.saveModel(a, .{
        .profile_key = input.channel_key,
        .model = input.model,
        .context_window = input.context_window,
        .output_max = input.output_max,
        .efforts = input.efforts,
        .supports_text = input.supports_text,
        .supports_vision = input.supports_vision,
    }) catch |err| return access.failure(a, err);
    return .{ .status = 204 };
}

pub fn handleSelect(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessModelSelectRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    runtime.host.selectModel(.{ .profile_key = input.channel_key, .model = input.model, .thinking = input.thinking }) catch |err| return access.failure(a, err);
    return .{ .status = 204 };
}

pub fn handleChannelSave(a: std.mem.Allocator, req: *const route.Request, _: *const route.PathParams) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const input = std.json.parseFromSliceLeaky(dto.HarnessChannelSaveRequest, a, req.body, .{}) catch return route.badRequest(a, "invalid JSON body");
    if (!std.mem.startsWith(u8, input.channel_key, "harness:")) return route.badRequest(a, "Harness profile keys must start with harness:");
    runtime.host.saveProfile(a, .{
        .profile_key = input.channel_key,
        .name = input.name,
        .base_url = input.base_url,
        .keys = input.keys,
        .channel_type = input.channel_type,
        .headers = input.headers,
        .icon = input.icon,
    }) catch |err| return access.failure(a, err);
    return .{ .status = 204 };
}

pub fn discoverModels(a: std.mem.Allocator, req: *const route.Request, profile_key: []const u8) !route.Response {
    const runtime = access.runtime(req) catch |err| return access.failure(a, err);
    const models = runtime.host.discoverModels(a, profile_key) catch |err| return access.failure(a, err);
    return .{ .status = 200, .content_type = "application/json", .body = try route.jsonify(a, .{ .models = models }) };
}
