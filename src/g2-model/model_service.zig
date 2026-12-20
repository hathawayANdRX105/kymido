//! 公开模型目录、提供商元数据与定价。
const std = @import("std");
const dto = @import("dto.zig");
const core_dto = @import("core_dto");
const route = @import("route");
const db = @import("db");
const values = @import("helper");
const db_rows = @import("db_row_values");

const Runtime = @import("db_runtime").Runtime;

// ── 本域路由与处理入口（与业务、查询同文件） ─────────────────────

/// 模型别名路由。
pub const routes = [_]route.Route{
    .{ .method = .get, .path = "/api/models", .handler = handleListModels, .meta = route.access.admin },
    .{ .method = .post, .path = "/api/models", .handler = handleCreateModel, .meta = route.access.admin },
    .{ .method = .put, .path = "/api/models/:key", .handler = handleUpdateModel, .meta = route.access.admin },
    .{ .method = .delete, .path = "/api/models/:key", .handler = handleDeleteModel, .meta = route.access.admin },
};

fn handleListModels(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    // 管理面全量；网关目录（public）走独立端口/鉴权，此处统一管理视图。
    const pq = try pageQuery(a, req, db.page_size_default);
    const page = try listPage(a, st, false, pq.page, pq.size);
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, page) };
}

fn handleCreateModel(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    _ = params;
    const st: *Runtime = route.storeAs(req, Runtime);
    const parsed = std.json.parseFromSliceLeaky(dto.ModelCreateRequest, a, req.body, .{}) catch
        return try badRequest(a, "invalid JSON body");
    const model_view = createRequest(a, st, parsed) catch |e| switch (e) {
        error.AliasTaken => return try envelope(a, .conflict, "alias already taken"),
        error.BadAlias, error.AliasConflict => return try badRequest(a, "invalid alias"),
        error.UpstreamRequired => return try badRequest(a, "upstream required"),
        error.BadRouting => return try badRequest(a, "invalid alias routing"),
        error.BadLlmIcon => return try badRequest(a, "llm_icon is invalid"),
        error.BadCapabilities => return try badRequest(a, "capabilities must be an array"),
        error.BadRating => return try badRequest(a, "rating must be an object"),
        error.BadSpeed => return try badRequest(a, "speed must be >= 0"),
        error.BadInputPrice, error.BadOutputPrice => return try badRequest(a, "price must be >= 0"),
        error.BadMultiplier => return try badRequest(a, "multiplier must be > 0"),
        error.BadMaxTokens => return try badRequest(a, "max_tokens must be >= 0"),
        error.BadContextWindow => return try badRequest(a, "context_window must be >= 0"),
        error.BadStatus => return try badRequest(a, "status must be 0 or 1"),
        else => return e,
    };
    return .{ .status = 201, .content_type = "application/json", .body = try jsonify(a, model_view) };
}

fn handleUpdateModel(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const parsed = std.json.parseFromSliceLeaky(dto.ModelUpdateRequest, a, req.body, .{}) catch
        return try badRequest(a, "invalid JSON body");
    const model_view = updateRequest(a, st, key, parsed) catch |e| switch (e) {
        error.NotFound => return try notFound(a, "model not found"),
        error.AliasTaken => return try envelope(a, .conflict, "alias already taken"),
        error.BadAlias, error.AliasConflict => return try badRequest(a, "invalid alias"),
        error.UpstreamRequired => return try badRequest(a, "upstream required"),
        error.BadRouting => return try badRequest(a, "invalid alias routing"),
        error.BadLlmIcon => return try badRequest(a, "llm_icon is invalid"),
        error.BadCapabilities => return try badRequest(a, "capabilities must be an array"),
        error.BadRating => return try badRequest(a, "rating must be an object"),
        error.BadSpeed => return try badRequest(a, "speed must be >= 0"),
        error.BadInputPrice, error.BadOutputPrice => return try badRequest(a, "price must be >= 0"),
        error.BadMultiplier => return try badRequest(a, "multiplier must be > 0"),
        error.BadMaxTokens, error.BadUsageCount => return try badRequest(a, "max_tokens must be >= 0"),
        error.BadContextWindow => return try badRequest(a, "context_window must be >= 0"),
        error.BadStatus => return try badRequest(a, "status must be 0 or 1"),
        else => return e,
    };
    return .{ .status = 200, .content_type = "application/json", .body = try jsonify(a, model_view) };
}

fn handleDeleteModel(a: std.mem.Allocator, req: *const route.Request, params: *const route.PathParams) !route.Response {
    const st: *Runtime = route.storeAs(req, Runtime);
    const key = params.get("key") orelse "";
    const removed = try remove(st, key);
    if (!removed) return try notFound(a, "model not found");
    return .{ .status = 204, .content_type = null, .body = "" };
}

const jsonify = route.jsonify;
const notFound = route.notFound;
const badRequest = route.badRequest;
const pageQuery = route.pageQuery;
const envelope = route.errorResponse;

pub fn listPage(a: std.mem.Allocator, store: *Runtime, public_only: bool, page: usize, size: usize) !dto.ModelPage {
    const page_no = db.normalizePage(page);
    const limit_size = db.clampPageSize(size);

    // 分页读取全部模型，按 alias 和 key 升序排列。
    const model_list_all = comptime db.sql(
        \\SELECT CAST(m.key AS TEXT) AS key, m.alias, m.description, m.upstream, m.owner, m.api_key, m.masked_key, m.model_type,
        \\       m.base_url, m.llm_icon, m.capabilities, m.speed, m.rating, m.usage_count, m.max_tokens,
        \\       m.is_vision, m.is_tool, m.status, m.input_per_1k, m.output_per_1k,
        \\       m.multiplier, m.context_window, m.routing, m.created_at, m.updated_at
        \\FROM api_models m
        \\ORDER BY m.alias, m.key
        \\LIMIT ? OFFSET ?
    );

    // 分页读取公开模型，按 alias 和 key 升序排列。
    const model_list_public = comptime db.sql(
        \\SELECT CAST(m.key AS TEXT) AS key, m.alias, m.description, m.upstream, m.owner, m.api_key, m.masked_key, m.model_type,
        \\       m.base_url, m.llm_icon, m.capabilities, m.speed, m.rating, m.usage_count, m.max_tokens,
        \\       m.is_vision, m.is_tool, m.status, m.input_per_1k, m.output_per_1k,
        \\       m.multiplier, m.context_window, m.routing, m.created_at, m.updated_at
        \\FROM api_models m
        \\WHERE m.status = 1
        \\ORDER BY m.alias, m.key
        \\LIMIT ? OFFSET ?
    );

    const total_sql = if (public_only)
        comptime db.sql("SELECT COUNT(*) AS n FROM api_models WHERE status = 1")
    else
        comptime db.sql("SELECT COUNT(*) AS n FROM api_models");
    const rows_sql = if (public_only) model_list_public else model_list_all;

    const totals = try store.query(a, total_sql, .{});
    const rows = try store.query(a, rows_sql, .{ @as(i64, @intCast(limit_size)), db.pageOffset(page_no, limit_size) });

    const views = try a.alloc(dto.ModelView, rows.len);

    for (rows, views) |row, *v| {
        const record = try rowView(a, row);
        v.* = try view(a, record);
    }

    return .{ .items = views, .total = @intCast(try totals[0].getInt("n")), .page = page_no, .size = limit_size };
}

pub fn get(a: std.mem.Allocator, store: *Runtime, key: []const u8) !?dto.ModelView {
    // 按 key 读取模型详情。
    const model_get = comptime db.sql(
        \\SELECT CAST(m.key AS TEXT) AS key, m.alias, m.description, m.upstream, m.owner, m.api_key, m.masked_key, m.model_type,
        \\       m.base_url, m.llm_icon, m.capabilities, m.speed, m.rating, m.usage_count, m.max_tokens,
        \\       m.is_vision, m.is_tool, m.status, m.input_per_1k, m.output_per_1k,
        \\       m.multiplier, m.context_window, m.routing, m.created_at, m.updated_at
        \\FROM api_models m
        \\WHERE m.key = ?
    );

    const rows = try store.query(a, model_get, .{key});

    if (rows.len == 0) return null;

    const record = try rowView(a, rows[0]);
    return try view(a, record);
}

/// 为管线兼容保留的旧别名入口。
pub fn create(a: std.mem.Allocator, store: *Runtime, alias: []const u8, upstream: []const u8) !dto.ModelView {
    return createRequest(a, store, .{ .alias = alias, .upstream = upstream });
}

pub fn createRequest(a: std.mem.Allocator, store: *Runtime, req: dto.ModelCreateRequest) !dto.ModelView {
    const alias = resolveCreateAlias(req) catch |e| switch (e) {
        error.AliasRequired => return error.BadAlias,
        else => return e,
    };

    try validate(alias, req.upstream, req.status, req.speed, req.input_per_1k, req.output_per_1k, req.multiplier, req.max_tokens, req.context_window);
    try validateLlmIcon(req.llm_icon);

    if (req.capabilities != .array) return error.BadCapabilities;
    if (req.rating != .object) return error.BadRating;
    if (req.routing) |routing| try validateRouting(a, store, routing);

    const masked = try values.maskSecret(a, req.api_key orelse "");
    const capabilities = try values.jsonText(a, req.capabilities);
    const rating = try values.jsonText(a, req.rating);

    // 创建模型，保存上游、定价和能力；key 由自增主键生成。
    const model_insert = comptime db.sql(
        \\INSERT INTO api_models
        \\    (alias, description, upstream, owner, llm_icon, api_key, masked_key, model_type, base_url, capabilities,
        \\     speed, rating, max_tokens, is_vision, is_tool, status, input_per_1k, output_per_1k,
        \\     multiplier, context_window, routing, created_at, updated_at)
        \\VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {now}, {now})
        \\RETURNING CAST(key AS TEXT) AS key
    );

    _ = try store.exec("BEGIN", .{});
    errdefer _ = store.exec("ROLLBACK", .{}) catch {};

    const inserted = store.query(a, model_insert, .{
        alias,                                                  req.description, req.upstream,   req.owner,                             req.llm_icon,                        req.api_key,          masked,           req.model_type,    req.base_url,
        capabilities,       req.speed,                                              rating,          req.max_tokens, @as(i64, if (req.is_vision) 1 else 0), @as(i64, if (req.is_tool) 1 else 0), @as(i64, req.status), req.input_per_1k, req.output_per_1k, req.multiplier,
        req.context_window, try std.json.Stringify.valueAlloc(a, req.routing, .{}),
    }) catch |e| switch (e) {
        error.DbExecFailed => return error.AliasTaken,
        else => return e,
    };
    const key = try a.dupe(u8, try inserted[0].getText("key"));

    _ = try store.exec("COMMIT", .{});

    return (try get(a, store, key)).?;
}

/// 为管线兼容保留的旧部分更新入口。
pub fn update(a: std.mem.Allocator, store: *Runtime, key: []const u8, alias: ?[]const u8, upstream: ?[]const u8, status: ?i16) !dto.ModelView {
    return updateRequest(a, store, key, .{
        .alias = if (alias) |al| core_dto.Patch([]const u8).set(al) else .{},
        .upstream = if (upstream) |up| core_dto.Patch([]const u8).set(up) else .{},
        .status = if (status) |s| core_dto.Patch(i16).set(s) else .{},
    });
}

pub fn updateRequest(a: std.mem.Allocator, store: *Runtime, key: []const u8, req: dto.ModelUpdateRequest) !dto.ModelView {
    const current = (try get(a, store, key)) orelse return error.NotFound;
    if (req.name.isSet() and req.alias.isSet() and !std.mem.eql(u8, req.name.inner.set, req.alias.inner.set)) return error.AliasConflict;
    const alias = if (req.name.isSet()) req.name.inner.set else if (req.alias.isSet()) req.alias.inner.set else current.alias;
    const description = req.description.resolve(current.description);
    const upstream = req.upstream.resolve(current.upstream);
    const owner = req.owner.resolve(current.owner);
    const model_type = req.model_type.resolve(current.model_type);
    const base_url = req.base_url.resolve(current.base_url);
    const llm_icon = req.llm_icon.resolveNullable(current.llm_icon);
    const speed = req.speed.resolve(current.speed);
    const usage_count = req.usage_count.resolve(current.usage_count);
    const max_tokens = req.max_tokens.resolve(current.max_tokens);
    const is_vision = req.is_vision.resolve(current.is_vision);
    const is_tool = req.is_tool.resolve(current.is_tool);
    const status = req.status.resolve(current.status);
    const input_per_1k = req.input_per_1k.resolve(current.input_per_1k);
    const output_per_1k = req.output_per_1k.resolve(current.output_per_1k);
    const multiplier = req.multiplier.resolve(current.multiplier);
    const context_window = req.context_window.resolveNullable(current.context_window);
    const capabilities_value = req.capabilities.resolve(current.capabilities);
    const rating_value = req.rating.resolve(current.rating);
    const routing = req.routing.resolveNullable(current.routing);
    if (req.routing.isSet()) try validateRouting(a, store, req.routing.inner.set);
    const api_key_change = req.api_key.inner != .missing;
    const stored_api_key: ?[]const u8 = if (api_key_change) null else blk: {
        // 未修改密钥时读取当前 api_key 用于保留。
        const rows = try store.query(a, comptime db.sql("SELECT api_key FROM api_models WHERE key = ?"), .{key});
        if (rows.len == 0) break :blk null;
        break :blk try db_rows.nullableText(rows[0], "api_key");
    };
    const api_key: ?[]const u8 = if (!api_key_change) stored_api_key else switch (req.api_key.inner) {
        .set => |text| if (text.len == 0) null else text,
        .clear => null,
        .missing => unreachable,
    };
    const masked = if (api_key_change) try values.maskSecret(a, api_key orelse "") else current.masked_key;

    try validateLlmIcon(llm_icon);
    try validate(alias, upstream, status, speed, input_per_1k, output_per_1k, multiplier, max_tokens, context_window);

    if (usage_count < 0) return error.BadUsageCount;
    if (capabilities_value != .array) return error.BadCapabilities;
    if (rating_value != .object) return error.BadRating;

    _ = try store.exec("BEGIN", .{});
    errdefer _ = store.exec("ROLLBACK", .{}) catch {};

    // 更新模型主表字段。
    _ = store.exec(comptime db.sql(
        \\UPDATE api_models SET alias = ?, description = ?, upstream = ?, owner = ?, llm_icon = ?, model_type = ?, base_url = ?,
        \\ capabilities = ?, speed = ?, rating = ?, usage_count = ?, max_tokens = ?, is_vision = ?,
        \\ is_tool = ?, status = ?, input_per_1k = ?, output_per_1k = ?, multiplier = ?,
        \\ context_window = ?, routing = ?, masked_key = ?, api_key = CASE WHEN ? THEN ? ELSE api_key END,
        \\ updated_at = {now} WHERE key = ?
    ), .{
        alias,
        description,
        upstream,
        owner,
        llm_icon,
        model_type,
        base_url,
        try values.jsonText(a, capabilities_value),
        speed,
        try values.jsonText(a, rating_value),
        usage_count,
        max_tokens,
        @as(i64, if (is_vision) 1 else 0),
        @as(i64, if (is_tool) 1 else 0),
        @as(i64, status),
        input_per_1k,
        output_per_1k,
        multiplier,
        context_window,
        try std.json.Stringify.valueAlloc(a, routing, .{}),
        masked,
        @as(i64, if (api_key_change) 1 else 0),
        api_key,
        key,
    }) catch |e| switch (e) {
        error.DbExecFailed => return error.AliasTaken,
        else => return e,
    };

    _ = try store.exec("COMMIT", .{});

    return (try get(a, store, key)).?;
}

pub fn remove(store: *Runtime, key: []const u8) !bool {
    // 按 key 删除模型。
    return (try store.exec(comptime db.sql("DELETE FROM api_models WHERE key = ?"), .{key})) > 0;
}

fn validateLlmIcon(icon: ?[]const u8) !void {
    const value = icon orelse return;
    // 图标目录由前端维护；后端只约束稳定标识的形状，避免每次扩充图标都要改这里。
    if (value.len == 0 or value.len > 64 or value[value.len - 1] == '-') return error.BadLlmIcon;
    if (!std.ascii.isLower(value[0])) return error.BadLlmIcon;
    for (value[1..]) |char| {
        if (!std.ascii.isLower(char) and !std.ascii.isDigit(char) and char != '-') return error.BadLlmIcon;
    }
}

fn resolveCreateAlias(req: dto.ModelCreateRequest) ![]const u8 {
    if (req.name) |name| {
        if (req.alias) |alias| if (!std.mem.eql(u8, name, alias)) return error.AliasConflict;
        return name;
    }
    return req.alias orelse error.AliasRequired;
}

fn validate(alias: []const u8, upstream: []const u8, status: i16, speed: f64, input: f64, output: f64, multiplier: f64, max_tokens: i64, context_window: ?i64) !void {
    if (alias.len == 0 or alias.len > 128) return error.BadAlias;
    if (upstream.len == 0) return error.UpstreamRequired;
    if (status != 0 and status != 1) return error.BadStatus;
    if (!std.math.isFinite(speed) or speed < 0) return error.BadSpeed;
    if (!std.math.isFinite(input) or input < 0) return error.BadInputPrice;
    if (!std.math.isFinite(output) or output < 0) return error.BadOutputPrice;
    if (!std.math.isFinite(multiplier) or multiplier <= 0) return error.BadMultiplier;
    if (max_tokens < 0) return error.BadMaxTokens;
    if (context_window) |value| if (value < 0) return error.BadContextWindow;
}

fn channelHasUpstreamModel(a: std.mem.Allocator, models_text: []const u8, upstream: []const u8) !bool {
    const models = try values.parseJson(a, models_text);
    if (models != .array) return false;

    for (models.array.items) |model| {
        const candidate = switch (model) {
            .string => |name| name,
            .object => |fields| blk: {
                const alias = switch (fields.get("alias") orelse continue) {
                    .string => |name| name,
                    else => continue,
                };
                break :blk switch (fields.get("upstream") orelse .null) {
                    .string => |name| if (name.len == 0) alias else name,
                    else => alias,
                };
            },
            else => continue,
        };

        if (std.mem.eql(u8, candidate, upstream)) return true;
    }

    return false;
}

fn validateRouting(a: std.mem.Allocator, store: *Runtime, routing: dto.ModelRouting) !void {
    if (routing.tiers.len == 0) return error.BadRouting;

    var route_keys: std.StringHashMapUnmanaged(void) = .empty;
    defer route_keys.deinit(a);

    for (routing.tiers, 0..) |tier, index| {
        if (tier.id.len == 0 or tier.priority > std.math.maxInt(u32) or tier.context_window > 10_000_000) return error.BadRouting;

        for (routing.tiers[0..index]) |previous| {
            if (std.mem.eql(u8, previous.id, tier.id)) return error.BadRouting;
            if (routing.strategy == .priority and previous.priority == tier.priority) return error.BadRouting;
            if (routing.strategy == .context and previous.context_window == tier.context_window) return error.BadRouting;
        }

        for (tier.routes) |candidate| {
            if (candidate.channel_key.len == 0 or candidate.upstream_model.len == 0) return error.BadRouting;
            const identity = try std.fmt.allocPrint(a, "{d}:{s}{s}", .{ candidate.channel_key.len, candidate.channel_key, candidate.upstream_model });
            if ((try route_keys.getOrPut(a, identity)).found_existing) return error.BadRouting;

            const rows = try store.query(a, comptime db.sql("SELECT models FROM channel WHERE key = ?"), .{candidate.channel_key});
            if (rows.len != 1 or !try channelHasUpstreamModel(a, try rows[0].getText("models"), candidate.upstream_model)) return error.BadRouting;
        }
    }

    var route_count: usize = 0;
    for (routing.tiers) |tier| route_count += tier.routes.len;
    if (route_count == 0) return error.BadRouting;
}

const ModelRow = struct {
    key: []const u8,
    alias: []const u8,
    description: []const u8,
    upstream: []const u8,
    owner: []const u8,
    api_key: ?[]const u8,
    masked_key: []const u8,
    llm_icon: ?[]const u8,
    model_type: []const u8,
    base_url: []const u8,
    capabilities: std.json.Value,
    speed: f64,
    rating: std.json.Value,
    usage_count: i64,
    max_tokens: i64,
    is_vision: bool,
    is_tool: bool,
    status: i16,
    input_per_1k: f64,
    output_per_1k: f64,
    multiplier: f64,
    context_window: ?i64,
    routing: ?dto.ModelRouting,
    created_at: []const u8,
    updated_at: []const u8,
};

fn rowView(a: std.mem.Allocator, row: db.Row) !ModelRow {
    return .{
        .key = try row.getText("key"),
        .alias = try row.getText("alias"),
        .description = try row.getText("description"),
        .upstream = try row.getText("upstream"),
        .owner = try row.getText("owner"),
        .api_key = try db_rows.nullableText(row, "api_key"),
        .masked_key = try row.getText("masked_key"),
        .model_type = try row.getText("model_type"),
        .base_url = try row.getText("base_url"),
        .llm_icon = try db_rows.nullableText(row, "llm_icon"),
        .capabilities = try values.parseJson(a, try row.getText("capabilities")),
        .speed = try row.getReal("speed"),
        .rating = try values.parseJson(a, try row.getText("rating")),
        .usage_count = try row.getInt("usage_count"),
        .max_tokens = try row.getInt("max_tokens"),
        .is_vision = (try row.getInt("is_vision")) != 0,
        .is_tool = (try row.getInt("is_tool")) != 0,
        .status = @intCast(try row.getInt("status")),
        .input_per_1k = try row.getReal("input_per_1k"),
        .output_per_1k = try row.getReal("output_per_1k"),
        .multiplier = try row.getReal("multiplier"),
        .context_window = try db_rows.nullableInt(row, "context_window"),
        .routing = try std.json.parseFromSliceLeaky(?dto.ModelRouting, a, try row.getText("routing"), .{}),
        .created_at = try row.getText("created_at"),
        .updated_at = try row.getText("updated_at"),
    };
}

fn view(a: std.mem.Allocator, row: ModelRow) !dto.ModelView {
    return .{
        .key = row.key,
        .alias = row.alias,
        .description = row.description,
        .name = row.alias,
        .upstream = row.upstream,
        .owner = row.owner,
        .model_type = row.model_type,
        .base_url = row.base_url,
        .llm_icon = row.llm_icon,
        .masked_key = if (row.masked_key.len > 0) row.masked_key else try values.maskSecret(a, row.api_key orelse ""),
        .capabilities = row.capabilities,
        .speed = row.speed,
        .rating = row.rating,
        .usage_count = row.usage_count,
        .max_tokens = row.max_tokens,
        .is_vision = row.is_vision,
        .is_tool = row.is_tool,
        .status = row.status,
        .input_per_1k = row.input_per_1k,
        .output_per_1k = row.output_per_1k,
        .multiplier = row.multiplier,
        .context_window = row.context_window,
        .routing = row.routing,
        .created_at = row.created_at,
        .updated_at = row.updated_at,
    };
}

test "别名完整字段与持久化往返" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    const created = try createRequest(a, &store, .{
        .name = "gpt-public",
        .upstream = "gpt-real",
        .owner = "admin",
        .api_key = "provider-model-secret",
        .llm_icon = "openai",
        .model_type = "chat",
        .base_url = "https://provider.example/v1",
        .capabilities = try values.parseJson(a, "[\"vision\",\"tools\"]"),
        .speed = 4.5,
        .rating = try values.parseJson(a, "{\"quality\":5}"),
        .max_tokens = 128000,
        .is_vision = true,
        .is_tool = true,
        .input_per_1k = 1.25,
        .output_per_1k = 2.5,
        .multiplier = 2,
        .context_window = 200000,
    });
    try std.testing.expectError(error.BadLlmIcon, createRequest(a, &store, .{
        .name = "invalid-icon",
        .upstream = "gpt-real",
        .llm_icon = "Bad Icon",
    }));
    try std.testing.expectEqualStrings("gpt-public", created.name);
    try std.testing.expectEqualStrings("openai", created.llm_icon.?);
    try std.testing.expectEqualStrings("admin", created.owner);
    try std.testing.expect(created.is_vision and created.is_tool);
    try std.testing.expectEqual(@as(?i64, 200000), created.context_window);
    try std.testing.expect(std.mem.indexOf(u8, created.masked_key, "provider-model-secret") == null);
    const serialized = try std.json.Stringify.valueAlloc(a, created, .{});
    try std.testing.expect(std.mem.indexOf(u8, serialized, "provider-model-secret") == null);
    try std.testing.expect(std.mem.indexOf(u8, serialized, "\"api_key\"") == null);

    const retained = try updateRequest(a, &store, created.key, .{
        .owner = core_dto.Patch([]const u8).set("OpenAI"),
    });
    try std.testing.expectEqualStrings("openai", retained.llm_icon.?);

    const replaced = try updateRequest(a, &store, created.key, .{
        .llm_icon = core_dto.Patch([]const u8).set("deepseek"),
    });
    try std.testing.expectEqualStrings("deepseek", replaced.llm_icon.?);
    try std.testing.expectError(error.BadLlmIcon, updateRequest(a, &store, created.key, .{
        .llm_icon = core_dto.Patch([]const u8).set("Bad Icon"),
    }));
    try std.testing.expectEqualStrings("deepseek", (try get(a, &store, created.key)).?.llm_icon.?);

    const updated = try updateRequest(a, &store, created.key, .{
        .alias = core_dto.Patch([]const u8).set("gpt-renamed"),
        .multiplier = core_dto.Patch(f64).set(4),
        .api_key = core_dto.Patch([]const u8).clear(),
        .llm_icon = core_dto.Patch([]const u8).clear(),
        .context_window = core_dto.Patch(i64).clear(),
        .status = core_dto.Patch(i16).set(0),
    });
    try std.testing.expectEqualStrings("gpt-renamed", updated.alias);
    try std.testing.expectEqual(@as(?i64, null), updated.context_window);
    try std.testing.expectEqualStrings("", updated.masked_key);
    try std.testing.expectEqual(@as(?[]const u8, null), updated.llm_icon);

    const all = try listPage(a, &store, false, 1, 20);
    try std.testing.expectEqual(@as(usize, 1), all.total);
    try std.testing.expectEqual(@as(usize, 0), (try listPage(a, &store, true, 1, 20)).items.len);
}

test "旧别名 CRUD 保持兼容" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();
    const model = try create(a, &store, "gpt-5", "gpt-5-upstream");
    try std.testing.expectEqual(@as(i16, 1), model.status);
    try std.testing.expectError(error.AliasTaken, create(a, &store, "gpt-5", "other"));
    const updated = try update(a, &store, model.key, null, "new-upstream", 0);
    try std.testing.expectEqualStrings("new-upstream", updated.upstream);
    try std.testing.expectError(error.NotFound, update(a, &store, "missing", "x", "y", null));
    try std.testing.expect(try remove(&store, model.key));
    try std.testing.expect(!try remove(&store, model.key));
}

test "图标与别名路由共同保存且无效路由不产生部分更新" {
    var arena = std.heap.ArenaAllocator.init(std.testing.allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var store = try @import("test_bootstrap").open(a, std.testing.io, ":memory:");
    defer store.close();

    _ = try store.exec(comptime db.sql(
        \\INSERT INTO channel (key, name, base_url, keys, models, created_at, updated_at)
        \\VALUES (?, ?, ?, ?, ?, {now}, {now})
    ), .{ @as(i64, 1), "Primary", "https://upstream.example.test", "[\"test-key\"]", "[\"upstream-model\"]" });

    const config: dto.ModelRouting = .{
        .strategy = .priority,
        .tiers = &.{.{
            .id = "primary",
            .priority = 5,
            .selector = .weighted_random,
            .routes = &.{.{ .channel_key = "1", .upstream_model = "upstream-model", .weight = 150 }},
        }},
    };
    const created = try createRequest(a, &store, .{
        .name = "public-model",
        .upstream = "legacy-upstream",
        .llm_icon = "openai",
        .routing = config,
    });

    try std.testing.expectEqualStrings("openai", created.llm_icon.?);
    try std.testing.expectEqualDeep(config, created.routing.?);

    const updated = try updateRequest(a, &store, created.key, .{
        .llm_icon = core_dto.Patch([]const u8).set("deepseek"),
        .routing = core_dto.Patch(dto.ModelRouting).set(config),
    });

    try std.testing.expectEqualStrings("deepseek", updated.llm_icon.?);
    try std.testing.expectEqualDeep(config, updated.routing.?);

    const invalid: dto.ModelRouting = .{
        .strategy = .priority,
        .tiers = &.{.{
            .id = "primary",
            .routes = &.{.{ .channel_key = "1", .upstream_model = "unmapped-model" }},
        }},
    };
    try std.testing.expectError(error.BadRouting, updateRequest(a, &store, created.key, .{
        .llm_icon = core_dto.Patch([]const u8).set("anthropic"),
        .routing = core_dto.Patch(dto.ModelRouting).set(invalid),
    }));

    const retained = (try get(a, &store, created.key)).?;

    try std.testing.expectEqualStrings("deepseek", retained.llm_icon.?);
    try std.testing.expectEqualDeep(config, retained.routing.?);

    const cleared = try updateRequest(a, &store, created.key, .{
        .llm_icon = core_dto.Patch([]const u8).clear(),
    });

    try std.testing.expect(cleared.llm_icon == null);
    try std.testing.expectEqualDeep(config, cleared.routing.?);
}
