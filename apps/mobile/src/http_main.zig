//! 单进程入口：一个 HTTP 监听承接全部路由——模型域管理面（reply/presets）、
//! Harness（/api/harness/*）与内嵌 gateway（/v1*、/healthz）。
//!
//! 不再拉起 http/harness/gateway 三个子进程，也不再有 `/api/gateway/*`
//! 控制面 HTTP：目录由 `model.gateway_catalog` 同进程直接构建给 gateway，
//! 结算事件直接写入同一个 models.db。Harness 模型请求直接调用内嵌 gateway
//! router（见 g2-harness-runtime/model.zig），不经过本机端口。
const std = @import("std");
const config = @import("config");
const process_config = @import("process_config");
const db = @import("db");
const db_runtime = @import("db_runtime");
const route = @import("route");
const http = @import("http");
const http_serve = @import("http_serve");
const model = @import("model");
const presets = @import("presets");
const harness = @import("harness");
const extension = @import("harness");
const harness_runtime = @import("harness_runtime");
const harness_tools = @import("harness_tools");
const gateway_runtime_mod = @import("gateway_runtime.zig");
const gateway_config = @import("gateway_config.zig");
const gateway_catalog_mod = @import("gateway_catalog.zig");
const gateway_http = @import("gateway_http.zig");
const schema = @import("server_schema");

const config_spec = [_]config.Spec{
    .{ .key = "config.auth.jwt_secret", .env = "KYMIDO_JWT_SECRET", .fallback = "" },
};

// 本地单用户模式：登录/账号体系暂不在本项目中，所有请求视为本地 root 用户。
// TODO: 公开版接入真正的认证后替换。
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

/// 同进程目录加载器 context：持有 models.db 运行时，按需借连接读目录。
const CatalogLoaderContext = struct {
    store: *db_runtime.Runtime,
};

fn loadCatalog(context: *anyopaque, a: std.mem.Allocator) anyerror!gateway_catalog_mod.Catalog {
    const self: *CatalogLoaderContext = @ptrCast(@alignCast(context));
    var leased = try self.store.acquireRequest();
    defer leased.releaseRequest();
    var wire = try model.gateway_catalog.load(a, &leased.conn.?);
    defer wire.deinit(a);
    return gateway_catalog_mod.Catalog.fromWire(a, &wire);
}

/// 同进程结算 Recorder context：结算工作线程直接写 models.db 的 usage_logs。
const UsageRecorderContext = struct {
    store: *db_runtime.Runtime,
};

fn recordUsage(context: *anyopaque, event: *const gateway_catalog_mod.UsageEvent) anyerror!void {
    const self: *UsageRecorderContext = @ptrCast(@alignCast(context));
    var leased = try self.store.acquireRequest();
    defer leased.releaseRequest();
    try model.usage.recordGatewayEvent(&leased, event);
}

/// 同一个监听上的路径分流：数据面路径交给内嵌 gateway，其余走管理面管线。
const CombinedHandler = struct {
    io: std.Io,
    options: http.Options,
    gateway: *gateway_runtime_mod.Gateway,

    pub fn handle(self: *CombinedHandler, a: std.mem.Allocator, request: http_serve.Request) anyerror!http_serve.Response {
        if (isGatewayPath(request.path)) {
            return gateway_http.handleGateway(a, self.gateway, request);
        }
        return http.handleAdmin(a, self.io, request, self.options);
    }
};

fn isGatewayPath(path: []const u8) bool {
    return std.mem.eql(u8, path, "/healthz") or
        std.mem.eql(u8, path, "/v1") or
        std.mem.startsWith(u8, path, "/v1/") or
        std.mem.startsWith(u8, path, "/v1beta");
}

pub fn run(init: std.process.Init) !void {
    const allocator = init.arena.allocator();
    const args = try init.minimal.args.toSlice(allocator);
    const harness_spec = [_]config.Spec{
        .{ .key = "config.harness.enabled", .env = "KYMIDO_HARNESS_ENABLED", .fallback = "false" },
        .{ .key = "config.harness.owner_key", .env = "KYMIDO_HARNESS_OWNER_KEY", .fallback = "" },
        .{ .key = "config.harness.cwd", .env = "KYMIDO_HARNESS_CWD", .fallback = "" },
        .{ .key = "config.harness.preset", .env = "KYMIDO_HARNESS_PRESET", .fallback = "" },
        .{ .key = "config.harness.max_concurrent_sessions", .env = "KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS", .fallback = "128" },
    };
    const spec_sets = [_]config.Set{ process_config.process_config, &config_spec, &harness_spec };
    var cfg = config.loadAllGroups(allocator, init.minimal.environ, args, spec_sets[0..]);
    defer cfg.deinit(allocator);
    const jwt_secret: []const u8 = cfg.value("config.auth.jwt_secret") orelse "";
    if (jwt_secret.len == 0) return error.JwtSecretRequired;

    var env = try std.process.Environ.createMap(init.minimal.environ, allocator);
    defer env.deinit();

    // 统一数据根目录：models.db 归管理面（model+presets），sessions.db 归 harness。
    const root = cfg.value("config.paths.data_dir") orelse ".kymido";
    const server_dir = try std.fs.path.join(allocator, &.{ root, "server" });
    try std.Io.Dir.cwd().createDirPath(init.io, server_dir);
    const models_target = try std.fs.path.join(allocator, &.{ server_dir, "models.db" });
    var store = try db_runtime.Runtime.open(allocator, init.io, models_target);
    defer store.close();
    try schema.apply(allocator, &store);

    // 内嵌 gateway：目录直接从 models.db 构建，结算直接写同库，无独立进程/端口。
    const loader_ctx = try allocator.create(CatalogLoaderContext);
    loader_ctx.* = .{ .store = &store };
    const recorder_ctx = try allocator.create(UsageRecorderContext);
    recorder_ctx.* = .{ .store = &store };
    const gateway_cfg = gateway_config.Config.load(allocator, init.minimal.environ);
    var out_buf: [4096]u8 = undefined;
    var out_writer: std.Io.File.Writer = .init(.stdout(), init.io, &out_buf);
    var gateway_runtime = try gateway_runtime_mod.Runtime.init(
        init.io,
        gateway_cfg,
        .{ .context = loader_ctx, .load_fn = loadCatalog },
        .{ .context = recorder_ctx, .record_fn = recordUsage },
        &out_writer.interface,
    );
    defer gateway_runtime.deinit();
    try out_writer.interface.flush();
    try gateway_runtime.startReload();

    // Harness 运行时：自己持有 sessions.db，模型请求直接走内嵌 gateway。
    var assembled_tools: ?harness_tools.Toolset = null;
    defer if (assembled_tools) |*value| value.deinit();
    var instance: ?harness.Runtime = null;
    defer if (instance) |*value| value.deinit();
    {
        const harness_dir = try std.fs.path.join(allocator, &.{ root, "harness" });
        try std.Io.Dir.cwd().createDirPath(init.io, harness_dir);
        const configured = cfg.value("config.harness.cwd") orelse "";
        const cwd = if (configured.len > 0) configured else try std.process.currentPathAlloc(init.io, allocator);
        if (!std.fs.path.isAbsolute(cwd)) return error.InvalidHarnessCwd;

        const preset_name = cfg.value("config.harness.preset") orelse "";
        const configured_preset = if (preset_name.len == 0) null else harness_tools.UsagePreset.parse(preset_name) orelse return error.InvalidHarnessPreset;
        var profile = try harness_tools.PlatformProfile.detect(std.heap.page_allocator, init.io, &env);
        defer profile.deinit();
        const host_os = profile.os;
        const preset = configured_preset orelse harness_tools.UsagePreset.initial(host_os, profile.pwsh != null);
        assembled_tools = try harness_tools.ToolsetBuilder.init(&profile, preset).build(std.heap.page_allocator);
        for (assembled_tools.?.diagnostics) |diagnostic| {
            std.debug.print("Harness: {s}\n", .{diagnostic.message()});
        }

        instance = try harness.Runtime.init(std.heap.page_allocator, init.io, .{
            .database_path = try std.fs.path.join(allocator, &.{ harness_dir, "sessions.db" }),
            .cwd = cwd,
            .home_dir = if (host_os == .windows) env.get("USERPROFILE") orelse cwd else env.get("HOME") orelse cwd,
            .tools = assembled_tools.?.tools,
            .max_concurrent_turns = std.fmt.parseInt(u32, cfg.value("config.harness.max_concurrent_sessions") orelse "128", 10) catch 128,
            // 模型请求内嵌到同进程 gateway：gateway 指针非空时不打开网络端口。
            .model = .{
                .base_url = "",
                .api_key = "local",
                .model = "",
                .gateway = gateway_runtime.gateway,
            },
        }, cfg.value("config.harness.owner_key") orelse "");
    }

    const groups = [_][]const route.Route{ &model.routes, &presets.routes, &extension.routes };
    const router = try allocator.create(route.Router);
    router.* = try route.Router.init(allocator, &groups);
    const assembly = http.pipeline.Assembly{ .router = router, .app_context = if (instance) |*value| @ptrCast(value) else null };
    const options = http.Options{
        .store = &store,
        .cfg = &cfg,
        .jwt_secret = jwt_secret,
        .web_root = cfg.value("config.server.web_root") orelse "",
        .auth = local_auth,
        .assembly = &assembly,
    };
    var combined = CombinedHandler{
        .io = init.io,
        .options = options,
        .gateway = gateway_runtime.gateway,
    };

    try http_serve.run(allocator, init.io, .{
        .listen = cfg.value("config.server.listen") orelse "127.0.0.1:3000",
        // LLM 请求体可能很大；统一由 gateway 的上限做内存防护。
        .max_body_bytes = gateway_cfg.max_request_bytes,
        .workers = 128,
        .handler = http_serve.Handler.from(CombinedHandler, &combined),
    });
}
