const std = @import("std");

/// db —— 存储访问。
///
/// 这里放两类东西：
///   * `Value` / `Row` —— 引擎无关的数据，所有后端同一种形状；
///   * `Dialect(Impl)` —— SQL 能力契约，一个编译期 trait
///     约束。引擎实现放在 `db/<engine>.zig`（当前只有 `db/sqlite.zig`），
///     每次调用都是直接、可内联的函数调用——没有 vtable、没有
///     运行时切换、没有 URL 嗅探。
///
/// 新增引擎：写 `db/<engine>.zig` 实现能力集，
/// 并在下方的 `Engine` 里加一行。`Dialect(Impl)` 中的
/// comptime 检查会在构建期拒绝不完整的实现。
///
/// 层规则：db 只依赖 std 与编译期引擎选项，绝不导入业务包。
/// 引擎无关的列值。
pub const Value = union(enum) {
    null,
    int: i64,
    text: []const u8,
    real: f64,
    boolean: bool,
};

/// 引擎无关的行。
pub const Row = struct {
    names: []const []const u8,
    values: []const Value,

    pub fn get(self: Row, name: []const u8) ?Value {
        for (self.names, self.values) |n, v| {
            if (std.mem.eql(u8, n, name)) return v;
        }
        return null;
    }

    pub fn getText(self: Row, name: []const u8) Error![]const u8 {
        return switch (self.get(name) orelse return Error.MissingColumn) {
            .text => |s| s,
            else => Error.WrongType,
        };
    }

    pub fn getInt(self: Row, name: []const u8) Error!i64 {
        return switch (self.get(name) orelse return Error.MissingColumn) {
            .int => |n| n,
            .real => |f| @intFromFloat(f),
            else => Error.WrongType,
        };
    }

    pub fn getReal(self: Row, name: []const u8) Error!f64 {
        return switch (self.get(name) orelse return Error.MissingColumn) {
            .real => |f| f,
            .int => |n| @floatFromInt(n),
            else => Error.WrongType,
        };
    }
};

/// SQL 能力契约（编译期 trait 约束）。`Dialect(Impl)` 在 `Impl`
/// 缺少某项能力时以定向消息让构建失败。
pub fn Dialect(comptime Impl: type) type {
    comptime {
        if (!@hasDecl(Impl, "dialect_name")) @compileError(@typeName(Impl) ++ " is not a db engine: missing dialect_name");
        if (!@hasDecl(Impl, "placeholder")) @compileError(@typeName(Impl) ++ " is not a db engine: missing placeholder");
        if (!@hasDecl(Impl, "now")) @compileError(@typeName(Impl) ++ " is not a db engine: missing now");
        if (!@hasDecl(Impl, "ilike")) @compileError(@typeName(Impl) ++ " is not a db engine: missing ilike");
        if (!@hasDecl(Impl, "optionalTextEq")) @compileError(@typeName(Impl) ++ " is not a db engine: missing optionalTextEq");
        if (!@hasDecl(Impl, "optionalTimeGte")) @compileError(@typeName(Impl) ++ " is not a db engine: missing optionalTimeGte");
        if (!@hasDecl(Impl, "optionalTimeLte")) @compileError(@typeName(Impl) ++ " is not a db engine: missing optionalTimeLte");
        if (!@hasDecl(Impl, "timeGte")) @compileError(@typeName(Impl) ++ " is not a db engine: missing timeGte");
        if (!@hasDecl(Impl, "timeLte")) @compileError(@typeName(Impl) ++ " is not a db engine: missing timeLte");
        if (!@hasDecl(Impl, "withinDays")) @compileError(@typeName(Impl) ++ " is not a db engine: missing withinDays");
        if (!@hasDecl(Impl, "sinceDays")) @compileError(@typeName(Impl) ++ " is not a db engine: missing sinceDays");
        if (!@hasDecl(Impl, "dayBucket")) @compileError(@typeName(Impl) ++ " is not a db engine: missing dayBucket");
        if (!@hasDecl(Impl, "afterNow")) @compileError(@typeName(Impl) ++ " is not a db engine: missing afterNow");
        checkPool(Impl.Pool);
        checkConn(Impl.Conn);
    }
    return struct {
        pub const name = Impl.dialect_name;

        /// 引擎的连接类型（当前为 sqlite.Conn）。消费方
        /// 直接看到具体类型——一个二进制一个引擎，
        /// 没有间接层。
        pub const Conn = Impl.Conn;

        /// 池拥有连接并借还连接；请求只持有租约。
        pub const Pool = Impl.Pool;

        /// SQL 语句中的第 n 个绑定占位符。
        pub fn placeholder(n: usize, buf: []u8) []const u8 {
            return Impl.placeholder(n, buf);
        }

        /// 当前时间戳表达式。
        pub fn now() []const u8 {
            return Impl.now();
        }

        /// 大小写不敏感的匹配谓词。
        pub fn ilike() []const u8 {
            return Impl.ilike();
        }
        pub fn optionalTextEq(comptime column: []const u8) []const u8 {
            return Impl.optionalTextEq(column);
        }

        pub fn optionalTimeGte(comptime column: []const u8) []const u8 {
            return Impl.optionalTimeGte(column);
        }

        pub fn optionalTimeLte(comptime column: []const u8) []const u8 {
            return Impl.optionalTimeLte(column);
        }

        pub fn timeGte(comptime column: []const u8) []const u8 {
            return Impl.timeGte(column);
        }

        pub fn timeLte(comptime column: []const u8) []const u8 {
            return Impl.timeLte(column);
        }

        pub fn withinDays(comptime column: []const u8) []const u8 {
            return Impl.withinDays(column);
        }

        pub fn sinceDays(comptime column: []const u8, comptime days: usize) []const u8 {
            return Impl.sinceDays(column, days);
        }

        pub fn dayBucket(comptime column: []const u8) []const u8 {
            return Impl.dayBucket(column);
        }

        pub fn afterNow(comptime column: []const u8) []const u8 {
            return Impl.afterNow(column);
        }

        /// 可选能力：带类型提示的占位符。没有类型化占位符的
        /// 后端暴露 `placeholder_typed = null`。
        pub const placeholder_typed: ?PlaceholderTyped = if (@hasDecl(Impl, "placeholder_typed")) Impl.placeholder_typed else null;
    };
}

/// 后端在占位符里可能需要提示的 SQL 类型。
pub const SqlType = enum { uuid, timestamptz };

/// 可选的类型化占位符能力的签名。
pub const PlaceholderTyped = *const fn (n: usize, ty: SqlType, buf: []u8) []const u8;

/// 编译期检查：引擎的 `Pool` 拥有连接并借还连接。连接本身不再
/// 负责打开/关闭——生命周期归池，请求只持有租约。
pub fn checkPool(comptime Impl: type) void {
    comptime {
        if (!@hasDecl(Impl, "init")) @compileError(@typeName(Impl) ++ " missing init");
        if (!@hasDecl(Impl, "deinit")) @compileError(@typeName(Impl) ++ " missing deinit");
        if (!@hasDecl(Impl, "acquire")) @compileError(@typeName(Impl) ++ " missing acquire");
        if (!@hasDecl(Impl, "release")) @compileError(@typeName(Impl) ++ " missing release");
    }
}

/// 编译期检查：连接的执行能力。打开/关闭归 Pool。
pub fn checkConn(comptime Impl: type) void {
    comptime {
        if (!@hasDecl(Impl, "exec")) @compileError(@typeName(Impl) ++ ".Conn missing exec");
        if (!@hasDecl(Impl, "query")) @compileError(@typeName(Impl) ++ ".Conn missing query");
        if (!@hasDecl(Impl, "rollback")) @compileError(@typeName(Impl) ++ ".Conn missing rollback");
    }
}

/// 现存的引擎。当前只有 SQLite（嵌入式形态）。
const Engine = enum { sqlite };

/// 引擎选择来自 build.zig 的模块构建选项（`-Dengine=sqlite`）。
pub const build_engine: Engine = std.meta.stringToEnum(Engine, @import("build_options").engine) orelse .sqlite;

/// 编译进本二进制的引擎。
pub const engine = Dialect(switch (build_engine) {
    .sqlite => @import("sqlite.zig"),
});

/// 面向 TEXT 时间戳的方言 SQL 片段。API 层直接组合这些片段，
/// 调用方不再按构建引擎分支。
pub const time = struct {
    pub fn optionalTextEq(comptime column: []const u8) []const u8 {
        return engine.optionalTextEq(column);
    }

    pub fn optionalGte(comptime column: []const u8) []const u8 {
        return engine.optionalTimeGte(column);
    }

    pub fn optionalLte(comptime column: []const u8) []const u8 {
        return engine.optionalTimeLte(column);
    }

    pub fn gte(comptime column: []const u8) []const u8 {
        return engine.timeGte(column);
    }

    pub fn lte(comptime column: []const u8) []const u8 {
        return engine.timeLte(column);
    }

    pub fn withinDays(comptime column: []const u8) []const u8 {
        return engine.withinDays(column);
    }

    pub fn sinceDays(comptime column: []const u8, comptime days: usize) []const u8 {
        return engine.sinceDays(column, days);
    }

    pub fn dayBucket(comptime column: []const u8) []const u8 {
        return engine.dayBucket(column);
    }

    pub fn afterNow(comptime column: []const u8) []const u8 {
        return engine.afterNow(column);
    }
};
/// 释放引擎 `query` 分配的内存：文本单元格、每行的
/// name/value 数组，以及行切片。之所以引擎无关，是因为行
/// 形状如此：查询返回的每个字符串都复制进了 `a`。
pub fn freeRows(a: std.mem.Allocator, rows: []Row) void {
    for (rows) |row| {
        for (row.values) |v| {
            if (v == .text) a.free(v.text);
        }
        for (row.names) |name| a.free(name);
        if (row.names.len != 0) a.free(row.names);
        if (row.values.len != 0) a.free(row.values);
    }
    if (rows.len != 0) a.free(rows);
}

test "SQL 模板展开 after_now 且不残留 {now}" {
    const query = comptime sql("SELECT ? WHERE x {after_now:expires_at} ?");
    try std.testing.expect(std.mem.indexOf(u8, query, "{now}") == null);
    try std.testing.expect(std.mem.indexOfScalar(u8, query, '}') == null);
    try std.testing.expect(std.mem.indexOf(u8, query, "$2") != null or std.mem.indexOf(u8, query, "?2") != null);
}

pub const Error = error{ MissingColumn, WrongType, NotInitialized };

test "行访问器" {
    const row = Row{
        .names = &.{ "key", "weight" },
        .values = &.{ .{ .text = "c1" }, .{ .int = 7 } },
    };
    try std.testing.expectEqualStrings("c1", try row.getText("key"));
    try std.testing.expectEqual(@as(i64, 7), try row.getInt("weight"));
    try std.testing.expectError(Error.MissingColumn, row.getText("nope"));
    try std.testing.expectError(Error.WrongType, row.getInt("key"));
}

test "编译期引擎通过同一接口应答" {
    var buf: [64]u8 = undefined;
    // 本构建包含哪个引擎是编译期事实；测试
    // 断言选中的那个，而不是把两者都硬编码。
    switch (build_engine) {
        .sqlite => {
            try std.testing.expectEqualStrings("?1", engine.placeholder(1, &buf));
            try std.testing.expectEqualStrings("LIKE", engine.ilike());
            try std.testing.expect(engine.placeholder_typed == null);
        },
    }
}

/// comptime SQL 模板：按出现顺序把原生 `?` 占位符
/// 重编号为编译期引擎的方言（postgres 用 $1，sqlite 用 ?1）。
/// 域文件写普通可读的 `?` SQL——本函数
/// 在编译期完成方言编号：
///
///     用法：const sql = comptime db.sql("SELECT * FROM channel WHERE key = ?");
///
/// （需要 comptime 调用——重编号发生在编译期。）
pub fn sql(comptime template: []const u8) []const u8 {
    comptime {
        @setEvalBranchQuota(100000);
        var out: []const u8 = "";
        var i: usize = 0;
        outer: while (i < template.len) : (i += 1) {
            // {now} -> 引擎的当前时间戳表达式。
            if (i + 5 <= template.len and std.mem.eql(u8, template[i .. i + 5], "{now}")) {
                out = out ++ engine.now();
                i += 4;
                continue;
            }
            // {expiry} -> refresh token 过期表达式（now + 30 天）。
            if (i + 8 <= template.len and std.mem.eql(u8, template[i .. i + 8], "{expiry}")) {
                const ttl = 30 * 24 * 3600; // 30 天（秒）
                if (std.mem.eql(u8, engine.name, "postgres")) {
                    out = out ++ std.fmt.comptimePrint("now() + interval '{d} seconds'", .{ttl});
                } else {
                    out = out ++ std.fmt.comptimePrint("datetime('now', '+{d} seconds')", .{ttl});
                }
                i += 7;
                continue;
            }
            // {ilike} -> 引擎无关的大小写不敏感 LIKE 片段。
            if (i + 7 <= template.len and std.mem.eql(u8, template[i .. i + 7], "{ilike}")) {
                out = out ++ engine.ilike();
                i += 6;
                continue;
            }
            // {time_gte:column}、{time_lte:column}、{after_now:column}、
            // {within_days:column}、{since_days:column}、{day_bucket:column}
            // -> 引擎相关的时间片段。SQL 文件保留列名，调用方不再拼接片段。
            const fragment_prefixes = [_]struct { prefix: []const u8, kind: enum { gte, lte, after, within, since, day } }{
                .{ .prefix = "{time_gte:", .kind = .gte },
                .{ .prefix = "{time_lte:", .kind = .lte },
                .{ .prefix = "{after_now:", .kind = .after },
                .{ .prefix = "{within_days:", .kind = .within },
                .{ .prefix = "{since_days:", .kind = .since },
                .{ .prefix = "{day_bucket:", .kind = .day },
            };
            for (fragment_prefixes) |fragment| {
                if (i + fragment.prefix.len <= template.len and
                    std.mem.eql(u8, template[i .. i + fragment.prefix.len], fragment.prefix))
                {
                    const tail = template[i + fragment.prefix.len ..];
                    const close = std.mem.indexOfScalar(u8, tail, '}') orelse
                        @compileError("unterminated SQL fragment placeholder");
                    const column = tail[0..close];
                    out = out ++ switch (fragment.kind) {
                        .gte => engine.timeGte(column),
                        .lte => engine.timeLte(column),
                        .after => engine.afterNow(column),
                        .within => engine.withinDays(column),
                        .since => engine.sinceDays(column, 30),
                        .day => engine.dayBucket(column),
                    };
                    i += fragment.prefix.len + close;
                    continue :outer;
                }
            }
            out = out ++ template[i .. i + 1];
        }

        var final: []const u8 = "";
        var placeholder: usize = 0;
        for (out, 0..) |byte, index| {
            if (byte == '?') {
                placeholder += 1;
                if (std.mem.eql(u8, engine.name, "postgres")) {
                    final = final ++ std.fmt.comptimePrint("${d}", .{placeholder});
                } else {
                    final = final ++ std.fmt.comptimePrint("?{d}", .{placeholder});
                }
            } else {
                final = final ++ out[index .. index + 1];
            }
        }
        return final;
    }
}

// ---------------------------------------------------------------------------
// 分页：常量与纯函数。
//
// SQL 文本里的分页一律写成 `LIMIT ? OFFSET ?` 并走绑定参数；
// 这里只负责把外部输入归一化，阈值集中一处，不散落到各域。
// 每个列表查询还必须用同样的过滤条件算一条 `COUNT(*)`，
// 以便响应给出稳定总数。
// ---------------------------------------------------------------------------

/// 页码从 1 起。
pub const page_default: usize = 1;
/// 每页默认条数。
pub const page_size_default: usize = 20;
/// 每页条数上限：超过按上限处理。
pub const page_size_max: usize = 100;

/// 归一化页码：0 视为第一页。
pub fn normalizePage(page: usize) usize {
    return if (page == 0) page_default else page;
}

/// 归一化每页条数：0 取默认值，超过上限按上限。
pub fn clampPageSize(size: usize) usize {
    if (size == 0) return page_size_default;
    return @min(size, page_size_max);
}

/// 页码换算成 OFFSET：饱和到 i64 上界。
/// 任意巨大的页码都不会让乘法溢出，只会得到一个必然空结果的偏移。
pub fn pageOffset(page: usize, size: usize) i64 {
    const steps = normalizePage(page) - 1;
    const offset = std.math.mul(usize, steps, size) catch std.math.maxInt(usize);
    return @intCast(@min(offset, @as(usize, @intCast(std.math.maxInt(i64)))));
}

/// 归一化后的分页参数。
pub const PageQuery = struct {
    page: usize,
    size: usize,
};

/// 查询串里的数字解析：非法文本按 0 处理（随后归一化默认值）。
fn parseCount(raw: ?[]const u8) usize {
    const text = raw orelse return 0;
    const value = std.fmt.parseInt(u64, text, 10) catch return 0;
    return @intCast(@min(value, @as(u64, std.math.maxInt(usize))));
}

/// 解析 page/size 查询参数。
///
/// * `size` 缺失时才接受遗留的 `page_size`；`size` 存在时以它为准，
///   即使它非法（此时回落默认条数），绝不回退到 `page_size`；
/// * 非法或 0 的 page 归一化为 1，非法或 0 的 size 用 `default_size`；
/// * size 超过上限按上限。
pub fn parsePageQuery(
    page_raw: ?[]const u8,
    size_raw: ?[]const u8,
    legacy_size_raw: ?[]const u8,
    default_size: usize,
) PageQuery {
    const size_source = size_raw orelse legacy_size_raw;
    const parsed_size = parseCount(size_source);
    return .{
        .page = normalizePage(parseCount(page_raw)),
        .size = if (parsed_size == 0) @min(default_size, page_size_max) else @min(parsed_size, page_size_max),
    };
}

test "分页归一化限制默认值与溢出" {
    try std.testing.expectEqual(@as(usize, 1), normalizePage(0));
    try std.testing.expectEqual(@as(usize, 1), normalizePage(1));
    try std.testing.expectEqual(@as(usize, 7), normalizePage(7));

    try std.testing.expectEqual(@as(usize, 20), clampPageSize(0));
    try std.testing.expectEqual(@as(usize, 5), clampPageSize(5));
    try std.testing.expectEqual(@as(usize, 100), clampPageSize(101));
    try std.testing.expectEqual(@as(usize, 100), clampPageSize(std.math.maxInt(usize)));

    try std.testing.expectEqual(@as(i64, 0), pageOffset(1, 20));
    try std.testing.expectEqual(@as(i64, 40), pageOffset(3, 20));
    // 极大页码饱和，不溢出。
    try std.testing.expectEqual(std.math.maxInt(i64), pageOffset(std.math.maxInt(usize), 100));
}

test "分页查询解析保持文档规定的优先级" {
    // 缺省
    const def = parsePageQuery(null, null, null, page_size_default);
    try std.testing.expectEqual(@as(usize, 1), def.page);
    try std.testing.expectEqual(@as(usize, 20), def.size);

    // 合法值
    const ok = parsePageQuery("3", "7", null, page_size_default);
    try std.testing.expectEqual(@as(usize, 3), ok.page);
    try std.testing.expectEqual(@as(usize, 7), ok.size);

    // 遗留 page_size 仅在 size 缺失时生效
    const legacy = parsePageQuery(null, null, "40", page_size_default);
    try std.testing.expectEqual(@as(usize, 40), legacy.size);

    // size 存在但非法：回落默认值，不回退 page_size
    const bad_size = parsePageQuery(null, "abc", "40", page_size_default);
    try std.testing.expectEqual(@as(usize, 20), bad_size.size);

    // 非法页码、0 页码都归一化为 1
    try std.testing.expectEqual(@as(usize, 1), parsePageQuery("x", "0", null, page_size_default).page);
    try std.testing.expectEqual(@as(usize, 1), parsePageQuery("0", "0", null, page_size_default).page);

    // 每页条数上限
    try std.testing.expectEqual(@as(usize, 100), parsePageQuery(null, "5000", null, page_size_default).size);

    // 自定义默认值（探活历史用 30）
    try std.testing.expectEqual(@as(usize, 30), parsePageQuery(null, null, null, 30).size);

    // 远超 usize 的页码不崩溃
    const huge = parsePageQuery("99999999999999999999999999", "100", null, page_size_default);
    try std.testing.expectEqual(@as(usize, 1), huge.page);
}
