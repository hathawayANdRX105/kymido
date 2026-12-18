//! read 发布、write 校验的文件版本、文本完整性和摘要语义。

const std = @import("std");
const Tool = @import("../root.zig").Tool;
const utils = @import("../utils.zig");

pub const max_file_bytes: u64 = 512 * 1024 * 1024;
pub const Hash = [64]u8;

/// 内容相同且元数据稳定时，可复用已验证的摘要和稀疏行索引。
pub const Identity = struct {
    inode: u64,
    size: u64,
    mtime_ns: i96,
    ctime_ns: i96,
};

pub fn identity(stat: std.Io.File.Stat) Identity {
    return .{
        .inode = @intCast(stat.inode),
        .size = stat.size,
        .mtime_ns = stat.mtime.nanoseconds,
        .ctime_ns = stat.ctime.nanoseconds,
    };
}

pub fn sameIdentity(left: Identity, right: Identity) bool {
    return left.inode == right.inode and left.size == right.size and
        left.mtime_ns == right.mtime_ns and left.ctime_ns == right.ctime_ns;
}

pub const HashBuilder = struct {
    state: std.crypto.hash.sha2.Sha256 = .init(.{}),

    pub fn update(self: *HashBuilder, bytes: []const u8) void {
        self.state.update(bytes);
    }

    pub fn final(self: *HashBuilder) Hash {
        var digest: [std.crypto.hash.sha2.Sha256.digest_length]u8 = undefined;
        self.state.final(&digest);
        return std.fmt.bytesToHex(digest, .lower);
    }
};

/// UTF-8 码点可能跨越块边界，最多暂存一个不完整的末尾码点。
pub const TextValidator = struct {
    pending: [4]u8 = undefined,
    pending_len: usize = 0,

    pub fn update(self: *TextValidator, chunk: []const u8) error{InvalidText}!void {
        if (chunk.len > 64 * 1024 or std.mem.indexOfScalar(u8, chunk, 0) != null) return error.InvalidText;

        var joined: [64 * 1024 + 4]u8 = undefined;
        @memcpy(joined[0..self.pending_len], self.pending[0..self.pending_len]);
        @memcpy(joined[self.pending_len .. self.pending_len + chunk.len], chunk);
        const bytes = joined[0 .. self.pending_len + chunk.len];
        const incomplete = incompleteUtf8Tail(bytes);
        if (!std.unicode.utf8ValidateSlice(bytes[0 .. bytes.len - incomplete])) return error.InvalidText;

        self.pending_len = incomplete;
        @memcpy(self.pending[0..incomplete], bytes[bytes.len - incomplete ..]);
    }

    pub fn finish(self: TextValidator) error{InvalidText}!void {
        if (self.pending_len != 0) return error.InvalidText;
    }
};

fn incompleteUtf8Tail(bytes: []const u8) usize {
    if (bytes.len == 0) return 0;

    var candidate = bytes.len;
    var continuation_count: usize = 0;
    while (candidate > 0 and continuation_count < 3 and bytes[candidate - 1] & 0xc0 == 0x80) : (continuation_count += 1) {
        candidate -= 1;
    }
    if (candidate == 0) return 0;

    const lead = bytes[candidate - 1];
    const expected: usize = if (lead >= 0xc2 and lead <= 0xdf)
        2
    else if (lead >= 0xe0 and lead <= 0xef)
        3
    else if (lead >= 0xf0 and lead <= 0xf4)
        4
    else
        return 0;
    const available = bytes.len - (candidate - 1);
    return if (available < expected) available else 0;
}

pub fn parseArgs(allocator: std.mem.Allocator, call: Tool.Call) (std.mem.Allocator.Error || error{InvalidArguments})!utils.Args {
    const parsed = std.json.parseFromSlice(std.json.Value, allocator, call.arguments, .{}) catch |err| switch (err) {
        error.OutOfMemory => return error.OutOfMemory,
        else => return error.InvalidArguments,
    };
    errdefer parsed.deinit();
    if (parsed.value != .object) return error.InvalidArguments;
    return .{ .parsed = parsed };
}

pub fn parseExpectedHash(args: utils.Args) error{InvalidHash}!?Hash {
    const value = args.parsed.value.object.get("expected_hash") orelse return null;
    const text = switch (value) {
        .string => |text| text,
        else => return error.InvalidHash,
    };
    if (text.len != 64) return error.InvalidHash;

    var normalized: Hash = undefined;
    for (text, &normalized) |character, *destination| {
        if (!std.ascii.isHex(character)) return error.InvalidHash;
        destination.* = std.ascii.toLower(character);
    }
    return normalized;
}

pub fn hash(contents: []const u8) Hash {
    var builder: HashBuilder = .{};
    builder.update(contents);
    return builder.final();
}

pub fn validateText(contents: []const u8) error{ FileTooLarge, InvalidText }!void {
    if (contents.len > max_file_bytes) return error.FileTooLarge;
    if (std.mem.indexOfScalar(u8, contents, 0) != null or !std.unicode.utf8ValidateSlice(contents)) {
        return error.InvalidText;
    }
}

pub fn result(allocator: std.mem.Allocator, call: Tool.Call, output: []const u8, failed: bool) Tool.Error!Tool.Result {
    const call_id = try allocator.dupe(u8, call.id);
    errdefer allocator.free(call_id);
    return .{ .call_id = call_id, .output = try allocator.dupe(u8, output), .failed = failed };
}

pub fn failure(allocator: std.mem.Allocator, call: Tool.Call, err: anyerror) Tool.Error!Tool.Result {
    const message = switch (err) {
        error.OutOfMemory => return error.OutOfMemory,
        error.InvalidArguments => "invalid arguments: expected a non-empty path and valid tool arguments",
        error.InvalidRange => "invalid range: start_line must be positive; line_count requires start_line and must be positive for read or non-negative for write",
        error.RangeOutOfBounds => "line range is outside the file; read the current file and retry",
        error.InvalidHash => "expected_hash must contain all 64 hexadecimal characters from read's file_hash",
        error.HashRequired => "expected_hash is required to modify an existing file; read it first",
        error.HashMismatch, error.FileChanged => "file changed; read the target range again and retry with its file_hash",
        error.FileNotFound => "no such file",
        error.FileTooLarge => "file or generated content exceeds 512 MiB",
        error.OutputTooLarge => "a requested line is too large to fit within the 256 KiB read response; choose another range",
        error.InvalidText => "file and content must be UTF-8 text without NUL bytes",
        error.NotRegularFile => "path is not a regular file",
        error.SymbolicLink => "write refuses a symbolic link at the destination path",
        error.PathAlreadyExists => "destination already exists; read it first and supply expected_hash",
        error.OutsideCwd => "path is outside the session cwd",
        else => @errorName(err),
    };
    return result(allocator, call, message, true);
}

test "文件版本：分块摘要与一次性摘要一致" {
    var builder: HashBuilder = .{};
    builder.update("hello ");
    builder.update("世界");
    try std.testing.expectEqualStrings(&hash("hello 世界"), &builder.final());
}

test "文件版本：UTF-8 校验跨块保留不完整码点" {
    var validator: TextValidator = .{};
    try validator.update("x\xe7\x94");
    try validator.update("\xb2\xe7\x95\x8c");
    try validator.finish();

    var invalid: TextValidator = .{};
    try invalid.update("\xe7\x94");
    try std.testing.expectError(error.InvalidText, invalid.finish());
}
