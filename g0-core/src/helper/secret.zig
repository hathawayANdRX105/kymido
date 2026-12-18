//! 密钥与令牌工具：掩码、随机十六进制、SHA-256 摘要。
//! 只依赖 std；明文只在调用方显式需要时出现，落库统一用摘要或掩码。
const std = @import("std");

pub fn maskSecret(a: std.mem.Allocator, secret: []const u8) ![]const u8 {
    if (secret.len == 0) return "";
    if (secret.len <= 10) {
        const out = try a.alloc(u8, secret.len);
        @memset(out, '*');
        return out;
    }
    return std.fmt.allocPrint(a, "{s}****{s}", .{ secret[0..6], secret[secret.len - 4 ..] });
}

pub fn randomHex(a: std.mem.Allocator, len: usize) ![]const u8 {
    var raw: [64]u8 = undefined;
    if (len > raw.len) return error.KeyGenFailed;
    if (comptime @import("builtin").os.tag == .linux) {
        if (std.os.linux.getrandom(raw[0..len].ptr, len, 0) != len) return error.KeyGenFailed;
    } else {
        return error.KeyGenFailed;
    }
    const digits = "0123456789abcdef";
    const out = try a.alloc(u8, len * 2);
    for (raw[0..len], 0..) |byte, i| {
        out[i * 2] = digits[byte >> 4];
        out[i * 2 + 1] = digits[byte & 0x0f];
    }
    return out;
}

pub fn sha256Hex(a: std.mem.Allocator, text: []const u8) ![]const u8 {
    var digest: [32]u8 = undefined;
    std.crypto.hash.sha2.Sha256.hash(text, &digest, .{});
    const out = try a.alloc(u8, 64);
    _ = std.fmt.bufPrint(out, "{s}", .{std.fmt.bytesToHex(digest, .lower)}) catch unreachable;
    return out;
}
