//! read 的分块扫描、完整行分页和有界稀疏索引缓存。

const std = @import("std");
const file_version = @import("file_version.zig");

pub const max_output_bytes: usize = 256 * 1024;
const body_limit = max_output_bytes - 512;
const chunk_bytes = 64 * 1024;
pub const small_file_limit: u64 = 4 * 1024 * 1024;
const checkpoint_interval: u64 = 1024 * 1024;
const max_checkpoints = 513;
const cache_slots = 8;

pub const Request = struct {
    start_line: u64 = 1,
    line_count: ?u64 = null,
    allow_empty: bool = true,
};

pub const Page = struct {
    body: []u8,
    returned_lines: u64,
    next_start_line: ?u64,
    total_lines: u64,
    digest: file_version.Hash,

    pub fn deinit(self: Page, allocator: std.mem.Allocator) void {
        allocator.free(self.body);
    }
};

const Checkpoint = struct { line: u64, offset: u64 };

pub const Metadata = struct {
    identity: file_version.Identity,
    digest: file_version.Hash,
    total_lines: u64,
    checkpoint_len: usize = 0,
    checkpoints: [max_checkpoints]Checkpoint = undefined,
};

const CacheKey = struct {
    identity: file_version.Identity,
    path_hash: u64,
};

const CacheEntry = struct {
    valid: bool = false,
    stamp: u64 = 0,
    key: CacheKey = undefined,
    metadata: Metadata = undefined,
};

var cache_mutex: std.Io.Mutex = .init;
var cache_entries: [cache_slots]CacheEntry = .{ .{}, .{}, .{}, .{}, .{}, .{}, .{}, .{} };
var cache_stamp: u64 = 0;

fn pathHash(path: []const u8) u64 {
    var hasher = std.hash.Wyhash.init(0);
    hasher.update(path);
    return hasher.final();
}

pub fn lookup(io: std.Io, path: []const u8, identity: file_version.Identity) !?Metadata {
    const key_hash = pathHash(path);
    try cache_mutex.lock(io);
    defer cache_mutex.unlock(io);

    for (&cache_entries) |*entry| {
        if (entry.valid and entry.key.path_hash == key_hash and file_version.sameIdentity(entry.key.identity, identity)) {
            cache_stamp +%= 1;
            entry.stamp = cache_stamp;
            return entry.metadata;
        }
    }
    return null;
}

fn remember(io: std.Io, path: []const u8, metadata: Metadata) !void {
    const key_hash = pathHash(path);
    try cache_mutex.lock(io);
    defer cache_mutex.unlock(io);

    var victim: usize = 0;
    var oldest: u64 = std.math.maxInt(u64);
    for (&cache_entries, 0..) |*entry, index| {
        if (entry.valid and entry.key.path_hash == key_hash and file_version.sameIdentity(entry.key.identity, metadata.identity)) {
            victim = index;
            oldest = 0;
            break;
        }
        if (!entry.valid) {
            victim = index;
            oldest = 0;
            break;
        }
        if (entry.stamp < oldest) {
            oldest = entry.stamp;
            victim = index;
        }
    }

    cache_stamp +%= 1;
    cache_entries[victim] = .{
        .valid = true,
        .stamp = cache_stamp,
        .key = .{ .identity = metadata.identity, .path_hash = key_hash },
        .metadata = metadata,
    };
}

const IndexBuilder = struct {
    metadata: Metadata,
    next_offset: u64 = checkpoint_interval,

    fn init(identity: file_version.Identity, size: u64) IndexBuilder {
        var result: IndexBuilder = .{ .metadata = .{
            .identity = identity,
            .digest = undefined,
            .total_lines = 0,
        } };
        if (size != 0) result.add(1, 0);
        return result;
    }

    fn add(self: *IndexBuilder, line: u64, offset: u64) void {
        if (self.metadata.checkpoint_len >= self.metadata.checkpoints.len) return;
        self.metadata.checkpoints[self.metadata.checkpoint_len] = .{ .line = line, .offset = offset };
        self.metadata.checkpoint_len += 1;
        self.next_offset = offset +| checkpoint_interval;
    }

    fn maybeAdd(self: *IndexBuilder, line: u64, offset: u64, file_size: u64) void {
        if (offset < file_size and offset >= self.next_offset) self.add(line, offset);
    }
};

const PageBuilder = struct {
    allocator: std.mem.Allocator,
    request: Request,
    body: std.ArrayList(u8) = .empty,
    returned_lines: u64 = 0,
    active_line: bool = false,
    line_number: u64 = 0,
    line_start_len: usize = 0,
    stopped_for_size: bool = false,

    fn init(allocator: std.mem.Allocator, request: Request) PageBuilder {
        return .{ .allocator = allocator, .request = request };
    }

    fn deinit(self: *PageBuilder) void {
        self.body.deinit(self.allocator);
    }

    fn deinitLine(self: *PageBuilder) void {
        self.body.items.len = self.line_start_len;
        self.active_line = false;
        self.stopped_for_size = true;
    }

    fn shouldCapture(self: *const PageBuilder, line_number: u64) bool {
        if (self.stopped_for_size or line_number < self.request.start_line) return false;
        if (self.request.line_count) |count| {
            if (line_number - self.request.start_line >= count) return false;
        }
        return true;
    }

    fn beginLine(self: *PageBuilder, line_number: u64) !void {
        if (self.active_line and self.line_number == line_number) return;
        if (!self.shouldCapture(line_number)) return;
        self.line_number = line_number;
        self.line_start_len = self.body.items.len;
        self.active_line = true;

        var prefix_buffer: [32]u8 = undefined;
        const prefix = try std.fmt.bufPrint(&prefix_buffer, "{d}: ", .{line_number});
        if (prefix.len > body_limit - self.body.items.len) {
            self.deinitLine();
            return;
        }
        try self.body.appendSlice(self.allocator, prefix);
    }

    fn addText(self: *PageBuilder, bytes: []const u8) !void {
        if (!self.active_line or bytes.len == 0) return;
        if (bytes.len > body_limit - self.body.items.len) {
            self.deinitLine();
            return;
        }
        try self.body.appendSlice(self.allocator, bytes);
    }

    fn endLine(self: *PageBuilder, terminated: bool) !void {
        if (!self.active_line) return;
        if (terminated and self.body.items.len > self.line_start_len and self.body.items[self.body.items.len - 1] == '\r') {
            self.body.items.len -= 1;
        }
        if (self.body.items.len == body_limit) {
            self.deinitLine();
            return;
        }
        try self.body.append(self.allocator, '\n');
        self.active_line = false;
        self.returned_lines += 1;
        if (self.request.line_count) |count| {
            if (self.returned_lines >= count) self.stopped_for_size = true;
        }
    }

    fn finish(self: *PageBuilder, total_lines: u64, digest: file_version.Hash) !Page {
        const available = if (self.request.start_line > total_lines)
            0
        else
            total_lines - self.request.start_line + 1;
        const requested = if (self.request.line_count) |count| @min(count, available) else available;
        if (self.returned_lines == 0 and requested > 0) return error.OutputTooLarge;

        const next = if (self.returned_lines < requested)
            self.request.start_line + self.returned_lines
        else
            null;
        return .{
            .body = try self.body.toOwnedSlice(self.allocator),
            .returned_lines = self.returned_lines,
            .next_start_line = next,
            .total_lines = total_lines,
            .digest = digest,
        };
    }
};

fn processChunk(
    builder: *PageBuilder,
    bytes: []const u8,
    base_offset: u64,
    file_size: u64,
    line_number: *u64,
    line_has_bytes: *bool,
    index: ?*IndexBuilder,
) !void {
    var cursor: usize = 0;
    while (cursor < bytes.len) {
        const newline = std.mem.indexOfScalarPos(u8, bytes, cursor, '\n') orelse {
            const tail = bytes[cursor..];
            if (tail.len > 0) {
                try builder.beginLine(line_number.*);
                try builder.addText(tail);
                line_has_bytes.* = true;
            }
            return;
        };

        const text = bytes[cursor..newline];
        try builder.beginLine(line_number.*);
        try builder.addText(text);
        try builder.endLine(true);
        line_has_bytes.* = false;
        line_number.* += 1;

        const next_offset = base_offset + @as(u64, @intCast(newline + 1));
        if (index) |points| points.maybeAdd(line_number.*, next_offset, file_size);
        cursor = newline + 1;
    }
}

fn validateRequest(request: Request, total_lines: u64) error{ InvalidRange, RangeOutOfBounds }!void {
    if (request.start_line == 0 or (request.line_count != null and request.line_count.? == 0)) return error.InvalidRange;
    if (total_lines == 0) {
        if (request.allow_empty and request.start_line == 1 and request.line_count == null) return;
        return error.RangeOutOfBounds;
    }
    if (request.start_line > total_lines) return error.RangeOutOfBounds;
}

pub fn renderBuffer(allocator: std.mem.Allocator, contents: []const u8, request: Request) !Page {
    try file_version.validateText(contents);
    const total_lines = countLines(contents);
    try validateRequest(request, total_lines);

    var builder = PageBuilder.init(allocator, request);
    defer builder.deinit();
    var line_number: u64 = 1;
    var line_has_bytes = false;
    try processChunk(&builder, contents, 0, @intCast(contents.len), &line_number, &line_has_bytes, null);
    if (line_has_bytes) {
        try builder.beginLine(line_number);
        try builder.endLine(false);
    }
    return builder.finish(total_lines, file_version.hash(contents));
}

pub fn scanAndRemember(
    file: std.Io.File,
    io: std.Io,
    allocator: std.mem.Allocator,
    path: []const u8,
    identity: file_version.Identity,
    size: u64,
    request: Request,
) !Page {
    var builder = PageBuilder.init(allocator, request);
    defer builder.deinit();
    var points = IndexBuilder.init(identity, size);
    var hasher: file_version.HashBuilder = .{};
    var validator: file_version.TextValidator = .{};
    var buffer: [chunk_bytes]u8 = undefined;
    var offset: u64 = 0;
    var line_number: u64 = 1;
    var line_has_bytes = false;

    while (offset < size) {
        const want: usize = @intCast(@min(@as(u64, buffer.len), size - offset));
        const amount = try file.readPositional(io, &.{buffer[0..want]}, offset);
        if (amount == 0) return error.FileChanged;
        const chunk = buffer[0..amount];
        hasher.update(chunk);
        try validator.update(chunk);
        try processChunk(&builder, chunk, offset, size, &line_number, &line_has_bytes, &points);
        offset += @intCast(amount);
    }
    if (offset != size) return error.FileChanged;
    try validator.finish();
    if (line_has_bytes) {
        try builder.beginLine(line_number);
        try builder.endLine(false);
        line_number += 1;
    }

    const after = try file.stat(io);
    if (!file_version.sameIdentity(identity, file_version.identity(after))) return error.FileChanged;

    const total_lines = line_number - 1;
    const digest = hasher.final();
    points.metadata.digest = digest;
    points.metadata.total_lines = total_lines;
    try validateRequest(request, total_lines);
    try remember(io, path, points.metadata);
    return builder.finish(total_lines, digest);
}

pub fn renderCached(
    file: std.Io.File,
    io: std.Io,
    allocator: std.mem.Allocator,
    metadata: Metadata,
    identity: file_version.Identity,
    size: u64,
    request: Request,
) !Page {
    try validateRequest(request, metadata.total_lines);
    if (metadata.total_lines == 0) return renderEmpty(allocator, request, metadata.digest);

    var checkpoint = metadata.checkpoints[0];
    for (metadata.checkpoints[0..metadata.checkpoint_len]) |candidate| {
        if (candidate.line > request.start_line) break;
        checkpoint = candidate;
    }

    var builder = PageBuilder.init(allocator, request);
    defer builder.deinit();
    var validator: file_version.TextValidator = .{};
    var buffer: [chunk_bytes]u8 = undefined;
    var offset = checkpoint.offset;
    var line_number = checkpoint.line;
    var line_has_bytes = false;

    while (offset < size and !builder.stopped_for_size) {
        const want: usize = @intCast(@min(@as(u64, buffer.len), size - offset));
        const amount = try file.readPositional(io, &.{buffer[0..want]}, offset);
        if (amount == 0) return error.FileChanged;
        const chunk = buffer[0..amount];
        try validator.update(chunk);
        try processChunk(&builder, chunk, offset, size, &line_number, &line_has_bytes, null);
        offset += @intCast(amount);
    }

    if (!builder.stopped_for_size) {
        try validator.finish();
        if (line_has_bytes) {
            try builder.beginLine(line_number);
            try builder.endLine(false);
        }
    }

    const after = try file.stat(io);
    if (!file_version.sameIdentity(identity, file_version.identity(after))) return error.FileChanged;
    return builder.finish(metadata.total_lines, metadata.digest);
}

fn renderEmpty(allocator: std.mem.Allocator, request: Request, digest: file_version.Hash) !Page {
    var builder = PageBuilder.init(allocator, request);
    defer builder.deinit();
    return builder.finish(0, digest);
}

fn countLines(contents: []const u8) u64 {
    if (contents.len == 0) return 0;
    return @intCast(std.mem.count(u8, contents, "\n") + @intFromBool(contents[contents.len - 1] != '\n'));
}
