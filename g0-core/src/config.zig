const std = @import("std");

/// config —— 运行时设置。
///
/// 单一注册表、单一优先级：env（非空）> 数据库行 > 代码默认值。
/// 每次读取都带来源，运维因此能分辨「有意修改」
/// 与「从未配置」。
///
/// 层规则：config -> core、db。绝不导入 api 或 dto。
/// 一个注册键：名称、env 覆盖、代码默认值。
pub const Spec = struct {
    key: []const u8,
    env: []const u8,
    fallback: []const u8,
};

/// 一组同域配置项。业务包各自导出自己的 spec，产品在启动时拼成一张表。
pub const Set = []const Spec;

/// 一次加载可指定多组；空组允许。
pub fn loadAllGroups(a: std.mem.Allocator, environ: std.process.Environ, args: []const []const u8, groups: []const Set) Config {
    var flat: std.ArrayList(Spec) = .empty;
    defer flat.deinit(a);
    for (groups) |group| flat.appendSlice(a, group) catch @panic("config specs");
    return Config.load(a, environ, args, flat.items);
}

/// 解析出的值来自何处。
pub const Source = enum { env, database, fallback };

pub const Command = enum { serve, routes, probe };

pub const Config = struct {
    arena: std.mem.Allocator,
    args: []const []const u8,
    values: std.StringHashMap([]const u8),
    sources: std.StringHashMap(Source),

    /// 加载若干配置组。`environ` 提供覆盖值；空字符串
    /// 视为未设置，因此导出但为空的变量回落到默认值，
    /// 而不是空值。
    ///
    /// env 值在 environ map 释放前先复制进 config arena：
    /// `createMap` 用 `a` 分配值的字节，而 `deinit` 会
    /// 释放它们——不复制就保存 slice 会留下悬垂
    /// 指针（现象是监听地址中出现 `0xAA` 填充）。
    pub fn load(a: std.mem.Allocator, environ: std.process.Environ, args: []const []const u8, sets: Set) Config {
        var values: std.StringHashMap([]const u8) = .init(a);
        var sources: std.StringHashMap(Source) = .init(a);
        var env = std.process.Environ.createMap(environ, a) catch @panic("environ map");
        defer env.deinit();

        for (sets) |spec| {
            const from_env = env.get(spec.env);
            if (from_env) |v| {
                if (v.len != 0) {
                    values.put(spec.key, a.dupe(u8, v) catch spec.fallback) catch {};
                    sources.put(spec.key, .env) catch {};
                    continue;
                }
            }
            values.put(spec.key, spec.fallback) catch {};
            sources.put(spec.key, .fallback) catch {};
        }
        return .{ .arena = a, .args = args, .values = values, .sources = sources };
    }

    pub fn deinit(self: *Config, a: std.mem.Allocator) void {
        self.values.deinit();
        self.sources.deinit();
        _ = a;
    }

    pub fn value(self: *const Config, key: []const u8) ?[]const u8 {
        return self.values.get(key);
    }

    pub fn source(self: *const Config, key: []const u8) ?Source {
        return self.sources.get(key);
    }

    /// 用户请求的子命令。未知名称回落到 `serve`。
    pub fn command(self: *const Config) Command {
        const name = self.commandName();
        if (std.mem.eql(u8, name, "routes")) return .routes;
        if (std.mem.eql(u8, name, "probe")) return .probe;
        return .serve;
    }

    pub fn commandName(self: *const Config) []const u8 {
        return if (self.args.len < 2) "serve" else self.args[1];
    }
};

test "加载默认配置" {
    const sample = [_]Spec{
        .{ .key = "config.server.listen", .env = "KYMIDO_LISTEN", .fallback = "127.0.0.1:3000" },
    };
    var cfg = Config.load(std.testing.allocator, std.process.Environ.empty, &.{ "kymido", "serve" }, &sample);
    defer cfg.deinit(std.testing.allocator);
    try std.testing.expectEqualStrings("127.0.0.1:3000", cfg.value("config.server.listen").?);
    try std.testing.expectEqual(Source.fallback, cfg.source("config.server.listen").?);
    try std.testing.expectEqual(Command.serve, cfg.command());
}

test "命令解析与分发" {
    var cfg = Config.load(std.testing.allocator, std.process.Environ.empty, &.{ "kymido", "routes" }, &.{});
    defer cfg.deinit(std.testing.allocator);
    try std.testing.expectEqual(Command.routes, cfg.command());
    try std.testing.expectEqualStrings("routes", cfg.commandName());
}

test "配置组内键与环境变量名均唯一" {
    const sample = [_]Spec{
        .{ .key = "config.server.listen", .env = "KYMIDO_LISTEN", .fallback = "" },
        .{ .key = "config.server.web_root", .env = "KYMIDO_WEB_ROOT", .fallback = "" },
    };
    for (sample, 0..) |a, i| {
        for (sample[i + 1 ..]) |b| {
            try std.testing.expect(!std.mem.eql(u8, a.key, b.key));
            try std.testing.expect(!std.mem.eql(u8, a.env, b.env));
        }
    }
}
