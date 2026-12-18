//! write 的大文件范围定位、变换复制和原子临时文件输出。

const std = @import("std");
const file_version = @import("../read/file_version.zig");
const line_range = @import("../read/line_range.zig");

const chunk_bytes = 64 * 1024;

pub const Plan = struct {
    span: line_range.Span,
    prefix_trim_bytes: usize,
    digest: file_version.Hash,
    newline_crlf: bool,
    prefix_ends_newline: bool,
    terminated: bool,
    whole_file: bool,

    fn newline(self: Plan) []const u8 {
        return if (self.newline_crlf) "\r\n" else "\n";
    }

    fn suffixLen(self: Plan, size: u64) u64 {
        return size - self.span.end;
    }
};

pub const OutputInfo = struct {
    byte_count: u64,
    digest: file_version.Hash,
};

fn isLastSelectedLine(line_number: u64, range: line_range.Range) bool {
    if (range.line_count == 0) return false;
    const start_line: u64 = @intCast(range.start_line);
    if (line_number < start_line) return false;
    return line_number - start_line == @as(u64, @intCast(range.line_count)) - 1;
}

pub fn scan(
    file: std.Io.File,
    io: std.Io,
    identity: file_version.Identity,
    size: u64,
    requested: ?line_range.Range,
) !Plan {
    var hasher: file_version.HashBuilder = .{};
    var validator: file_version.TextValidator = .{};
    var buffer: [chunk_bytes]u8 = undefined;
    var offset: u64 = 0;
    var line_number: u64 = 1;
    var line_start: u64 = 0;
    var line_has_bytes = false;
    var total_lines: u64 = 0;
    var previous_byte: ?u8 = null;
    var last_newline_crlf = false;
    var selected_newline_crlf: ?bool = null;
    var start_offset: ?u64 = if (requested == null or requested.?.start_line == 1) 0 else null;
    var end_offset: ?u64 = if (requested) |range| if (range.line_count == 0 and range.start_line == 1) 0 else null else null;
    var prefix_ends_newline = false;
    var prefix_width: usize = 0;

    while (offset < size) {
        const want: usize = @intCast(@min(@as(u64, buffer.len), size - offset));
        const amount = try file.readPositional(io, &.{buffer[0..want]}, offset);
        if (amount == 0) return error.FileChanged;
        const chunk = buffer[0..amount];
        hasher.update(chunk);
        try validator.update(chunk);

        var cursor: usize = 0;
        while (cursor < chunk.len) {
            const newline_at = std.mem.indexOfScalarPos(u8, chunk, cursor, '\n') orelse {
                const tail = chunk[cursor..];
                if (tail.len > 0) line_has_bytes = true;
                break;
            };
            if (newline_at > cursor) line_has_bytes = true;

            const absolute_newline = offset + @as(u64, @intCast(newline_at));
            const crlf = if (newline_at > 0)
                chunk[newline_at - 1] == '\r'
            else
                previous_byte != null and previous_byte.? == '\r';
            if (requested) |range| {
                if (start_offset) |start| {
                    if (selected_newline_crlf == null and absolute_newline >= start) selected_newline_crlf = crlf;
                }
                if (isLastSelectedLine(line_number, range)) {
                    end_offset = absolute_newline + 1;
                }
            }

            total_lines += 1;
            last_newline_crlf = crlf;
            line_number += 1;
            line_start = absolute_newline + 1;
            if (requested) |range| {
                if (start_offset == null and line_number == range.start_line) {
                    start_offset = line_start;
                    prefix_ends_newline = true;
                    prefix_width = if (last_newline_crlf) 2 else 1;
                }
                if (range.line_count == 0 and start_offset != null) end_offset = start_offset;
            }

            previous_byte = '\n';
            cursor = newline_at + 1;
            line_has_bytes = false;
        }

        if (chunk.len > 0) previous_byte = chunk[chunk.len - 1];
        offset += @intCast(amount);
    }
    if (offset != size) return error.FileChanged;
    try validator.finish();

    const terminated = previous_byte != null and previous_byte.? == '\n';
    if (line_has_bytes) {
        total_lines += 1;
        if (requested) |range| {
            if (start_offset == null and line_number == range.start_line) {
                start_offset = line_start;
                prefix_ends_newline = line_start > 0;
                prefix_width = if (last_newline_crlf) 2 else if (prefix_ends_newline) 1 else 0;
            }
            if (isLastSelectedLine(line_number, range)) end_offset = size;
        }
    }

    const after = try file.stat(io);
    if (!file_version.sameIdentity(identity, file_version.identity(after))) return error.FileChanged;

    if (requested) |range| {
        const total_lines_usize = std.math.cast(usize, total_lines) orelse return error.RangeOutOfBounds;
        _ = try line_range.selectedCount(range, total_lines_usize, .write);
        if (start_offset == null and range.start_line == total_lines + 1) {
            start_offset = size;
            prefix_ends_newline = terminated;
            prefix_width = if (terminated) if (last_newline_crlf) 2 else 1 else 0;
        }
        const start = start_offset orelse return error.RangeOutOfBounds;
        if (range.line_count == 0) end_offset = start;
        const end = end_offset orelse return error.RangeOutOfBounds;
        if (end < start) return error.RangeOutOfBounds;
        const span = line_range.Span{
            .start = @intCast(start),
            .end = @intCast(end),
            .start_line = range.start_line,
            .line_count = range.line_count,
        };
        const suffix_empty = end == size;
        const digest = hasher.final();
        return .{
            .span = span,
            .prefix_trim_bytes = if (range.line_count > 0 and suffix_empty and !terminated) @min(prefix_width, @as(usize, @intCast(start))) else 0,
            .digest = digest,
            .newline_crlf = selected_newline_crlf orelse last_newline_crlf,
            .prefix_ends_newline = prefix_ends_newline,
            .terminated = terminated,
            .whole_file = false,
        };
    }

    return .{
        .span = .{ .start = 0, .end = @intCast(size), .start_line = if (total_lines == 0) 0 else 1, .line_count = @intCast(total_lines) },
        .prefix_trim_bytes = 0,
        .digest = hasher.final(),
        .newline_crlf = false,
        .prefix_ends_newline = false,
        .terminated = terminated,
        .whole_file = true,
    };
}

const Sink = struct {
    file: std.Io.File,
    io: std.Io,
    buffer: [chunk_bytes]u8 = undefined,
    buffered: usize = 0,
    total: u64 = 0,
    hasher: file_version.HashBuilder = .{},

    fn append(self: *Sink, bytes: []const u8) !void {
        if (@as(u64, @intCast(bytes.len)) > file_version.max_file_bytes - self.total - self.buffered) return error.FileTooLarge;
        var cursor: usize = 0;
        while (cursor < bytes.len) {
            const count = @min(self.buffer.len - self.buffered, bytes.len - cursor);
            @memcpy(self.buffer[self.buffered .. self.buffered + count], bytes[cursor .. cursor + count]);
            self.buffered += count;
            cursor += count;
            if (self.buffered == self.buffer.len) try self.flush();
        }
    }

    fn flush(self: *Sink) !void {
        if (self.buffered == 0) return;
        const bytes = self.buffer[0..self.buffered];
        try self.file.writeStreamingAll(self.io, bytes);
        self.hasher.update(bytes);
        self.total += @intCast(self.buffered);
        self.buffered = 0;
    }

    fn finish(self: *Sink) !OutputInfo {
        try self.flush();
        return .{ .byte_count = self.total, .digest = self.hasher.final() };
    }
};

fn writeReplacement(sink: *Sink, content: []const u8, plan: Plan, source_size: u64) !void {
    if (content.len == 0) return;
    if (plan.span.start > 0 and !plan.prefix_ends_newline) try sink.append(plan.newline());

    var lines = line_range.Lines.init(content);
    while (lines.next()) |line| {
        try sink.append(content[line.start..line.content_end]);
        if (line.end < content.len or plan.suffixLen(source_size) > 0 or plan.terminated) {
            try sink.append(plan.newline());
        }
    }
}

pub fn transform(
    source: std.Io.File,
    io: std.Io,
    identity: file_version.Identity,
    size: u64,
    plan: Plan,
    content: []const u8,
    expected: file_version.Hash,
    destination: std.Io.File,
) !OutputInfo {
    var sink: Sink = .{ .file = destination, .io = io };
    var source_hasher: file_version.HashBuilder = .{};
    var source_buffer: [chunk_bytes]u8 = undefined;
    var offset: u64 = 0;
    var replacement_written = false;
    const prefix_end = if (content.len == 0) plan.span.start - plan.prefix_trim_bytes else plan.span.start;

    if (plan.whole_file) {
        try sink.append(content);
        replacement_written = true;
    } else if (prefix_end == 0) {
        try writeReplacement(&sink, content, plan, size);
        replacement_written = true;
    }

    while (offset < size) {
        const want: usize = @intCast(@min(@as(u64, source_buffer.len), size - offset));
        const amount = try source.readPositional(io, &.{source_buffer[0..want]}, offset);
        if (amount == 0) return error.FileChanged;
        const chunk = source_buffer[0..amount];
        source_hasher.update(chunk);
        const chunk_start = offset;
        const chunk_end = offset + @as(u64, @intCast(amount));

        if (!replacement_written) {
            if (chunk_start < prefix_end) {
                const prefix_end_in_chunk = @min(chunk_end, @as(u64, @intCast(prefix_end)));
                try sink.append(chunk[0..@intCast(prefix_end_in_chunk - chunk_start)]);
            }
            if (chunk_end >= prefix_end) {
                try writeReplacement(&sink, content, plan, size);
                replacement_written = true;
            }
        }

        const suffix_start = @max(chunk_start, @as(u64, @intCast(plan.span.end)));
        if (chunk_end > suffix_start) {
            try sink.append(chunk[@intCast(suffix_start - chunk_start)..@intCast(chunk_end - chunk_start)]);
        }
        offset = chunk_end;
    }

    if (!replacement_written) try writeReplacement(&sink, content, plan, size);
    if (!std.mem.eql(u8, &expected, &source_hasher.final())) return error.HashMismatch;
    const after = try source.stat(io);
    if (!file_version.sameIdentity(identity, file_version.identity(after))) return error.FileChanged;
    return sink.finish();
}

pub fn hashFile(file: std.Io.File, io: std.Io, identity: file_version.Identity) !file_version.Hash {
    const before = try file.stat(io);
    if (before.kind != .file or before.size > file_version.max_file_bytes) return error.FileTooLarge;
    if (!file_version.sameIdentity(identity, file_version.identity(before))) return error.FileChanged;

    var hasher: file_version.HashBuilder = .{};
    var validator: file_version.TextValidator = .{};
    var buffer: [chunk_bytes]u8 = undefined;
    var offset: u64 = 0;
    while (offset < before.size) {
        const want: usize = @intCast(@min(@as(u64, buffer.len), before.size - offset));
        const amount = try file.readPositional(io, &.{buffer[0..want]}, offset);
        if (amount == 0) return error.FileChanged;
        const chunk = buffer[0..amount];
        hasher.update(chunk);
        try validator.update(chunk);
        offset += @intCast(amount);
    }
    try validator.finish();
    const after = try file.stat(io);
    if (!file_version.sameIdentity(identity, file_version.identity(after))) return error.FileChanged;
    return hasher.final();
}

test "write scan：极大行范围不发生终点加法溢出" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();

    const file = try tmp.dir.createFile(std.testing.io, "text.txt", .{ .read = true });
    defer file.close(std.testing.io);
    try file.writeStreamingAll(std.testing.io, "first\nsecond\n");
    const identity = file_version.identity(try file.stat(std.testing.io));

    try std.testing.expectError(
        error.RangeOutOfBounds,
        scan(file, std.testing.io, identity, 13, .{
            .start_line = std.math.maxInt(usize),
            .line_count = std.math.maxInt(usize),
        }),
    );
}
