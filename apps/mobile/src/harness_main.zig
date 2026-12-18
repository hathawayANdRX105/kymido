//! Harness HTTP 服务进程：/api/harness/*（会话、对话 SSE、工作区、模型选择）。
//!
//! 独立进程运行（默认 127.0.0.1:3001），由 kymido-dev（bootstrap）启动与看护；
//! 与 gateway、管理面（reply+presets）进程互不干扰。监听地址来自
//! `config.harness.listen`（环境变量 KYMIDO_HARNESS_LISTEN）。
const std = @import("std");
const config = @import("config");
const process_config = @import("process_config");
const db_runtime = @import("db_runtime");
const route = @import("route");
const http = @import("http");
const harness = @import("harness");
const harness_native = @import("harness_native");
const extension = @import("harness_extension");

const config_spec = [_]config.Spec{
    .{ .key = "config.auth.jwt_secret", .env = "KYMIDO_JWT_SECRET", .fallback = "" },
    .{ .key = "config.harness.listen", .env = "KYMIDO_HARNESS_LISTEN", .fallback = "127.0.0.1:3001" },
};

// 本地单用户模式：登录/账号体系暂不在本项目中，所有请求视为本地 root 用户。
const LocalClaims = struct {
    sub: []const u8 = "local",
    role: i64 = 100,
};

fn verifyAccess(_: *anyopaque, a: std.mem.Allocator, _: *db_runtime.Runtime, _: []const u8, _: []const u8) anyerror!*anyopaque {
    const claims = try a.create(LocalClaims);
    claims.* = .{};
    return claims;
}

fn claimSub(claims: *const anyopaque) []const u8 {
    return @as(*const LocalClaims, @ptrCast(@alignCast(claims))).sub;
}

fn claimRole(claims: *const anyopaque) i64 {
    return @as(*const LocalClaims, @ptrCast(@alignCast(claims))).role;
}

const local_auth = http.pipeline.Auth{
    .context = undefined,
    .verify_access = verifyAccess,
    .claim_sub = claimSub,
    .claim_role = claimRole,
};

pub fn run(init: std.process.Init) !void {
    const allocator = init.arena.allocator();
    const args = try init.minimal.args.toSlice(allocator);
    // harness 的 spec 与 core 的 Spec 同形但不同名义类型：逐条转换后合并。
    var harness_specs: [harness_native.config_spec.len]config.Spec = undefined;
    for (harness_native.config_spec, 0..) |spec, i| {
        harness_specs[i] = .{ .key = spec.key, .env = spec.env, .fallback = spec.fallback };
    }
    const spec_sets = [_]config.Set{ process_config.process_config, &config_spec, harness_specs[0..] };
    var cfg = config.loadAllGroups(allocator, init.minimal.environ, args, spec_sets[0..]);
    defer cfg.deinit(allocator);
    const jwt_secret: []const u8 = cfg.value("config.auth.jwt_secret") orelse "";
    if (jwt_secret.len == 0) return error.JwtSecretRequired;

    var env = try std.process.Environ.createMap(init.minimal.environ, allocator);
    defer env.deinit();

    var assembled_tools: ?harness.mi.assembly.Toolset = null;
    defer if (assembled_tools) |*value| value.deinit();
    var instance: ?harness.Runtime = null;
    defer if (instance) |*value| value.deinit();

    {
        // 统一数据根目录：本进程只使用其中的 harness/ 子目录。
        const root = cfg.value("config.paths.data_dir") orelse ".kymido";
        const directory = try std.fs.path.join(allocator, &.{ root, "harness" });
        try std.Io.Dir.cwd().createDirPath(init.io, directory);
        const configured = cfg.value("config.harness.cwd") orelse "";
        const cwd = if (configured.len > 0) configured else try std.process.currentPathAlloc(init.io, allocator);
        if (!std.fs.path.isAbsolute(cwd)) return error.InvalidHarnessCwd;

        const preset_name = cfg.value("config.harness.preset") orelse "";
        const configured_preset = if (preset_name.len == 0) null else harness.mi.assembly.UsagePreset.parse(preset_name) orelse return error.InvalidHarnessPreset;
        var profile = try harness.mi.assembly.PlatformProfile.detect(std.heap.page_allocator, init.io, &env);
        defer profile.deinit();
        const host_os = profile.os;
        const preset = configured_preset orelse harness.mi.assembly.UsagePreset.initial(host_os, profile.pwsh != null);
        assembled_tools = try harness.mi.assembly.ToolsetBuilder.init(&profile, preset).build(std.heap.page_allocator);
        for (assembled_tools.?.diagnostics) |diagnostic| {
            std.debug.print("Harness: {s}\n", .{diagnostic.message()});
        }

        instance = try harness.Runtime.init(std.heap.page_allocator, init.io, .{
            .database_path = try std.fs.path.join(allocator, &.{ directory, "sessions.db" }),
            .cwd = cwd,
            .home_dir = if (host_os == .windows) env.get("USERPROFILE") orelse cwd else env.get("HOME") orelse cwd,
            .tools = assembled_tools.?.tools,
            .max_concurrent_turns = std.fmt.parseInt(u32, cfg.value("config.harness.max_concurrent_sessions") orelse "128", 10) catch 128,
        }, cfg.value("config.harness.owner_key") orelse "");
    }

    // 模型清单以网关目录为准（reply 的渠道/别名配置 -> 网关可路由的 publicModel）。
    // 后台线程定期把目录同步到本地 sessions.db 的 `gateway` profile。
    const http_url = env.get("KYMIDO_HTTP_URL") orelse "";
    const gateway_url = env.get("KYMIDO_GATEWAY_URL") orelse "";
    const control_token = env.get("GATEWAY_CONTROL_TOKEN") orelse "";
    if (http_url.len > 0 and gateway_url.len > 0 and control_token.len > 0) {
        const sync = try allocator.create(Sync);
        sync.* = .{
            .io = init.io,
            .host = instance.?.host,
            .http_url = http_url,
            .gateway_url = gateway_url,
            .control_token = control_token,
        };
        const thread = try std.Thread.spawn(.{}, syncLoop, .{sync});
        thread.detach();
    }

    // 管线 dispatch 要求 store 非空（请求租约才可取得）；harness 的 handler 不用它。
    var store = try db_runtime.Runtime.open(allocator, init.io, ":memory:");
    defer store.close();

    const groups = [_][]const route.Route{&extension.routes};
    const router = try allocator.create(route.Router);
    router.* = try route.Router.init(allocator, &groups);
    const assembly = http.pipeline.Assembly{ .router = router, .app_context = if (instance) |*value| @ptrCast(value) else null };

    try http.serve(allocator, init.io, cfg.value("config.harness.listen") orelse "127.0.0.1:3001", .{
        .store = &store,
        .cfg = &cfg,
        .jwt_secret = jwt_secret,
        .control_token = "",
        .web_root = "",
        .auth = local_auth,
        .assembly = &assembly,
    });
}

// ── 模型清单同步：网关目录 -> harness 的 `gateway` profile ───────────────

const sync_interval_ns: u64 = 5 * std.time.ns_per_s;

const Sync = struct {
    io: std.Io,
    host: *harness.mi.host.Runtime,
    http_url: []const u8,
    gateway_url: []const u8,
    control_token: []const u8,
};

fn syncLoop(sync: *Sync) void {
    while (true) {
        syncOnce(sync) catch |err| {
            std.debug.print("[harness] model sync failed: {s}\n", .{@errorName(err)});
        };
        std.Io.sleep(sync.io, .fromNanoseconds(sync_interval_ns), .awake) catch {};
    }
}

fn syncOnce(sync: *Sync) !void {
    const alloc = std.heap.smp_allocator;
    const url = try std.fmt.allocPrint(alloc, "{s}/api/gateway/catalog", .{sync.http_url});
    defer alloc.free(url);

    var client: std.http.Client = .{ .allocator = alloc, .io = sync.io };
    defer client.deinit();
    var body: std.Io.Writer.Allocating = .init(alloc);
    defer body.deinit();
    const headers = [_]std.http.Header{.{ .name = "X-Gateway-Control-Token", .value = sync.control_token }};
    const result = try client.fetch(.{
        .location = .{ .url = url },
        .extra_headers = &headers,
        .response_writer = &body.writer,
    });
    if (result.status != .ok) return error.CatalogStatus;

    var parsed = try std.json.parseFromSlice(std.json.Value, alloc, body.written(), .{});
    defer parsed.deinit();
    if (parsed.value != .object) return error.CatalogShape;
    const units_val = parsed.value.object.get("units") orelse return error.CatalogShape;
    if (units_val != .array) return error.CatalogShape;

    // 收集可路由的公开模型名（目录 units 的 publicModel），去重。
    var names: std.StringHashMapUnmanaged(void) = .empty;
    defer {
        var kit = names.keyIterator();
        while (kit.next()) |k| alloc.free(k.*);
        names.deinit(alloc);
    }
    for (units_val.array.items) |unit| {
        if (unit != .object) continue;
        const pm = unit.object.get("publicModel") orelse continue;
        if (pm != .string or pm.string.len == 0) continue;
        if (names.contains(pm.string)) continue;
        const owned = try alloc.dupe(u8, pm.string);
        try names.put(alloc, owned, {});
    }

    // 本地网关 profile：base_url 指向 gateway 的 /v1；api_key 占位（网关 open 形态不校验）。
    try sync.host.saveProfile(alloc, .{
        .profile_key = "gateway",
        .name = "本地网关",
        .channel_type = "openai",
        .base_url = sync.gateway_url,
        .keys = &.{"local"},
    });
    var it = names.keyIterator();
    while (it.next()) |name| {
        sync.host.saveModel(alloc, .{
            .profile_key = "gateway",
            .model = name.*,
            .alias = name.*,
            .efforts = &.{ "low", "medium", "high" },
            .configured = true,
        }) catch |err| {
            std.debug.print("[harness] saveModel({s}) failed: {s}\n", .{ name.*, @errorName(err) });
        };
    }

    // 没有选中有效模型时选第一个（listModels 的分配用 arena 回收）。
    var arena = std.heap.ArenaAllocator.init(alloc);
    defer arena.deinit();
    const catalog = sync.host.listModels(arena.allocator()) catch return;
    const valid = std.mem.eql(u8, catalog.selected.profile_key, "gateway") and names.contains(catalog.selected.model);
    if (!valid) {
        var it2 = names.keyIterator();
        if (it2.next()) |first| {
            sync.host.selectModel(.{ .profile_key = "gateway", .model = first.*, .thinking = "off" }) catch {};
        }
    }
}
