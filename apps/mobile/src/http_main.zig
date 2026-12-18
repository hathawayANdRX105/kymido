//! 管理面 HTTP 服务进程：reply（渠道/别名/探针/预设/网关控制面）+ presets。
//!
//! 独立进程运行（默认 127.0.0.1:3000），由 kymido-dev（bootstrap）启动与看护；
//! 与 gateway、harness 进程互不干扰。监听地址来自 `config.server.listen`。
const std = @import("std");
const config = @import("config");
const process_config = @import("process_config");
const db = @import("db");
const db_runtime = @import("db_runtime");
const route = @import("route");
const http = @import("http");
const reply = @import("reply");
const presets = @import("presets");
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

fn authorizeControl(_: *anyopaque, presented: ?[]const u8, expected: []const u8) anyerror!void {
    return reply.gateway_control_transport.authorizeControl(presented, expected);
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
    .control_authorize = authorizeControl,
    .claim_sub = claimSub,
    .claim_role = claimRole,
};

pub fn run(init: std.process.Init) !void {
    const allocator = init.arena.allocator();
    const args = try init.minimal.args.toSlice(allocator);
    const spec_sets = [_]config.Set{ process_config.process_config, &config_spec };
    var cfg = config.loadAllGroups(allocator, init.minimal.environ, args, spec_sets[0..]);
    defer cfg.deinit(allocator);

    const jwt_secret: []const u8 = cfg.value("config.auth.jwt_secret") orelse "";
    if (jwt_secret.len == 0) return error.JwtSecretRequired;

    var env = try std.process.Environ.createMap(init.minimal.environ, allocator);
    defer env.deinit();

    // 统一数据根目录：本进程只使用其中的 server/ 子目录。
    const root = cfg.value("config.paths.data_dir") orelse ".kymido";
    const directory = try std.fs.path.join(allocator, &.{ root, "server" });
    try std.Io.Dir.cwd().createDirPath(init.io, directory);
    const target = try std.fs.path.join(allocator, &.{ directory, "kymido.db" });
    var store = try db_runtime.Runtime.open(allocator, init.io, target);
    defer store.close();
    try schema.apply(allocator, &store);

    const groups = [_][]const route.Route{ &reply.routes, &presets.routes };
    const router = try allocator.create(route.Router);
    router.* = try route.Router.init(allocator, &groups);
    const assembly = http.pipeline.Assembly{ .router = router, .app_context = null };

    try http.serve(allocator, init.io, cfg.value("config.server.listen") orelse "127.0.0.1:3000", .{
        .store = &store,
        .cfg = &cfg,
        .jwt_secret = jwt_secret,
        .control_token = env.get("GATEWAY_CONTROL_TOKEN") orelse "",
        .web_root = cfg.value("config.server.web_root") orelse "",
        .auth = local_auth,
        .assembly = &assembly,
    });
}
