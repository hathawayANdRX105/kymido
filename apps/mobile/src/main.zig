//! kymido-mobile：移动端产品。一个可执行文件，多种角色（multicall）：
//!
//!   kymido-mobile serve    （默认）启动器：启动并看护下面三个进程
//!   kymido-mobile http     管理面（reply 渠道/别名/探针/控制面 + presets）
//!   kymido-mobile harness  Harness HTTP 服务（/api/harness/*）
//!   kymido-mobile gateway  模型请求网关（/v1…）
//!
//! 启动器起进程用 `std.process.spawn`；失联重启是事件驱动的：每个子进程一个
//! `pidfd`，用 `poll` 等“孩子退出”事件（不轮询）。SIGINT/SIGTERM/SIGHUP 通过
//! 信号处理器的自管道唤醒同一个 poll，然后杀掉全部孩子并退出。
const std = @import("std");
const http_main = @import("http_main.zig");
const harness_main = @import("harness_main.zig");
const gateway_main = @import("gateway_main.zig");

const Role = enum { serve, http, harness, gateway };

pub fn main(init: std.process.Init) !void {
    const allocator = init.arena.allocator();
    const args = try init.minimal.args.toSlice(allocator);
    const role: Role = if (args.len < 2) .serve else std.meta.stringToEnum(Role, args[1]) orelse .serve;
    switch (role) {
        .serve => return supervise(init),
        .http => return http_main.run(init),
        .harness => return harness_main.run(init),
        .gateway => return gateway_main.run(init),
    }
}

const Component = struct {
    name: []const u8,
    path: []const u8,
    role: []const u8,
    env: std.process.Environ.Map,
    child: std.process.Child,
    pidfd: std.posix.fd_t,
    restarts: u32 = 0,
};

var signal_pipe: [2]std.posix.fd_t = .{ -1, -1 };

fn onSignal(sig: std.posix.SIG) callconv(.c) void {
    _ = sig;
    if (signal_pipe[1] >= 0) {
        const byte = [_]u8{1};
        _ = std.posix.system.write(signal_pipe[1], &byte, 1);
    }
}

fn openPidfd(pid: std.posix.pid_t) !std.posix.fd_t {
    const rc = std.os.linux.pidfd_open(pid, 0);
    switch (std.os.linux.errno(rc)) {
        .SUCCESS => return @intCast(rc),
        else => return error.PidfdFailed,
    }
}

fn spawnComponent(io: std.Io, comp: *Component) !void {
    var child = try std.process.spawn(io, .{
        .argv = &.{ comp.path, comp.role },
        .environ_map = &comp.env,
        .stdin = .inherit,
        .stdout = .inherit,
        .stderr = .inherit,
    });
    const pid = child.id orelse return error.SpawnFailed;
    errdefer child.kill(io);
    const fd = try openPidfd(pid);
    comp.child = child;
    comp.pidfd = fd;
}

fn supervise(init: std.process.Init) !void {
    const allocator = init.arena.allocator();
    const io = init.io;

    // 自己的环境（继承给孩子，并在此基础上覆写各自的监听地址等）。
    var own_env = try std.process.Environ.createMap(init.minimal.environ, allocator);
    defer own_env.deinit();

    const default_http = "127.0.0.1:3000";
    const default_harness = "127.0.0.1:3001";
    const default_gateway = "127.0.0.1:3002";

    const http_listen = own_env.get("KYMIDO_LISTEN") orelse default_http;
    const harness_listen = own_env.get("KYMIDO_HARNESS_LISTEN") orelse default_harness;
    const gateway_listen = own_env.get("GATEWAY_LISTEN") orelse default_gateway;

    // 控制面令牌：没有就随机生成，三个进程（管理面、网关）共用。
    var token: []const u8 = own_env.get("GATEWAY_CONTROL_TOKEN") orelse "";
    if (token.len == 0) {
        var raw: [16]u8 = undefined;
        std.Io.random(io, &raw);
        const hex = std.fmt.bytesToHex(raw, .lower);
        token = try allocator.dupe(u8, &hex);
    }
    const control_url = try std.fmt.allocPrint(allocator, "http://{s}", .{http_listen});
    const gateway_url = try std.fmt.allocPrint(allocator, "http://{s}/v1", .{gateway_listen});

    // 一个可执行文件扮演全部角色：孩子就是自己的副本，用 argv 区分。
    var exe_buf: [4096]u8 = undefined;
    const exe_len = try std.Io.Dir.readLinkAbsolute(io, "/proc/self/exe", &exe_buf);
    const self_exe = try allocator.dupe(u8, exe_buf[0..exe_len]);

    // 信号 → 自管道 → poll 醒来。
    var pipe_fds: [2]std.posix.fd_t = undefined;
    _ = std.posix.system.pipe(&pipe_fds);
    signal_pipe = .{ pipe_fds[0], pipe_fds[1] };
    var action: std.posix.Sigaction = std.mem.zeroes(std.posix.Sigaction);
    action.handler = .{ .handler = @ptrCast(&onSignal) };
    action.mask = std.mem.zeroes(@TypeOf(action.mask));
    action.flags = std.posix.SA.RESTART;
    std.posix.sigaction(std.posix.SIG.INT, &action, null);
    std.posix.sigaction(std.posix.SIG.TERM, &action, null);
    std.posix.sigaction(std.posix.SIG.HUP, &action, null);

    // 三个子进程的环境：继承自己 + 各自覆写。
    var gateway_env = try own_env.clone(allocator);
    defer gateway_env.deinit();
    try gateway_env.put("GATEWAY_LISTEN", gateway_listen);
    try gateway_env.put("GATEWAY_CONTROL_URL", control_url);
    try gateway_env.put("GATEWAY_CONTROL_TOKEN", token);
    if (gateway_env.get("GATEWAY_RELOAD_SECS") == null) try gateway_env.put("GATEWAY_RELOAD_SECS", "2");

    var http_env = try own_env.clone(allocator);
    defer http_env.deinit();
    try http_env.put("KYMIDO_LISTEN", http_listen);
    try http_env.put("GATEWAY_CONTROL_TOKEN", token);

    var harness_env = try own_env.clone(allocator);
    defer harness_env.deinit();
    try harness_env.put("KYMIDO_HARNESS_LISTEN", harness_listen);
    try harness_env.put("KYMIDO_GATEWAY_URL", gateway_url);
    try harness_env.put("KYMIDO_HTTP_URL", control_url);
    try harness_env.put("GATEWAY_CONTROL_TOKEN", token);

    var components = [_]Component{
        .{ .name = "http", .path = self_exe, .role = "http", .env = http_env, .child = undefined, .pidfd = -1 },
        .{ .name = "harness", .path = self_exe, .role = "harness", .env = harness_env, .child = undefined, .pidfd = -1 },
        .{ .name = "gateway", .path = self_exe, .role = "gateway", .env = gateway_env, .child = undefined, .pidfd = -1 },
    };

    for (&components, 0..) |*comp, index| {
        // gateway 启动时立即拉管理面目录：稍等前两个进程起来监听。
        if (index == components.len - 1) std.Io.sleep(io, .fromNanoseconds(300 * std.time.ns_per_ms), .awake) catch {};
        spawnComponent(io, comp) catch |err| {
            std.debug.print("[bootstrap] failed to start {s}: {s}\n", .{ comp.name, @errorName(err) });
            for (&components) |*other| {
                if (other.pidfd >= 0) other.child.kill(io);
            }
            return err;
        };
        std.debug.print("[bootstrap] {s} started pid={d}\n", .{ comp.name, comp.child.id orelse 0 });
    }

    // 事件循环：poll 等 pidfd 可读（孩子退出）或信号自管道可读。
    var shutdown = false;
    while (!shutdown) {
        var pollfds: [components.len + 1]std.posix.pollfd = undefined;
        for (&components, 0..) |*comp, i| {
            pollfds[i] = .{ .fd = comp.pidfd, .events = std.posix.POLL.IN, .revents = 0 };
        }
        pollfds[components.len] = .{ .fd = signal_pipe[0], .events = std.posix.POLL.IN, .revents = 0 };

        _ = std.posix.poll(&pollfds, -1) catch |err| {
            std.debug.print("[bootstrap] poll failed: {s}\n", .{@errorName(err)});
            break;
        };

        if (pollfds[components.len].revents != 0) {
            shutdown = true;
            break;
        }

        for (&components, 0..) |*comp, i| {
            if (pollfds[i].revents == 0) continue;
            const term = comp.child.wait(io) catch |err| {
                std.debug.print("[bootstrap] {s} wait failed: {s}\n", .{ comp.name, @errorName(err) });
                break;
            };
            _ = std.posix.system.close(comp.pidfd);
            comp.pidfd = -1;
            comp.restarts += 1;
            std.debug.print("[bootstrap] {s} exited ({t}); restarting (#{d})\n", .{ comp.name, term, comp.restarts });
            // 简单退避，避免立刻重复崩溃时死循环。
            std.Io.sleep(io, .fromNanoseconds(200 * std.time.ns_per_ms), .awake) catch {};
            spawnComponent(io, comp) catch |err| {
                std.debug.print("[bootstrap] {s} restart failed: {s}\n", .{ comp.name, @errorName(err) });
                continue;
            };
            std.debug.print("[bootstrap] {s} restarted pid={d}\n", .{ comp.name, comp.child.id orelse 0 });
        }
    }

    // 退出：收掉全部孩子与管道。
    for (&components) |*comp| {
        if (comp.pidfd >= 0) {
            comp.child.kill(io);
            _ = std.posix.system.close(comp.pidfd);
            comp.pidfd = -1;
        }
    }
    _ = std.posix.system.close(signal_pipe[0]);
    _ = std.posix.system.close(signal_pipe[1]);
    signal_pipe = .{ -1, -1 };
}
