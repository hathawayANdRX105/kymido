//! `packages/core/src/helper` —— 跨业务共享的纯值工具。
//!
//! 这里没有“值类型”或领域记录：记录在 `core`、线上形状在 `dto`。本模块只放
//! 只依赖 std / db 的**无状态函数**，按用途分成五个文件：
//!
//! | 文件 | 职责 |
//! |---|---|
//! | `json.zig` | JSON 解析/序列化、字符串数组、对象递归合并 |
//! | `time.zig` | UTC 时间戳校验、解析、格式化与秒偏移 |
//! | `secret.zig` | 密钥掩码、随机十六进制、SHA-256 摘要 |
//! | `row.zig` | 可空列投影（REAL/BOOL）与币种代码规范化 |
//! | `text.zig` | 切片成员判断 |
//!
//! 命名规则：文件名说明“对什么做操作”，函数名说明“做什么”。业务包通过
//! `helper` 模块名导入本文件；新增能力时先判断是否真的被两个以上业务共用。

const std = @import("std");

pub const json = @import("json.zig");
pub const time = @import("time.zig");
pub const secret = @import("secret.zig");
pub const row = @import("row.zig");
pub const text = @import("text.zig");

// ── 兼容导出：旧调用点使用扁平名字，逐条转发到各自文件 ─────────────
pub const parseJson = json.parseJson;
pub const jsonText = json.jsonText;
pub const stringArrayValue = json.stringArrayValue;
pub const stringArray = json.stringArray;
pub const mergeObjects = json.mergeObjects;

pub const validTimestamp = time.validTimestamp;
pub const nowTimestamp = time.nowTimestamp;
pub const addSeconds = time.addSeconds;
pub const parseTimestamp = time.parseTimestamp;
pub const formatTimestamp = time.formatTimestamp;

pub const maskSecret = secret.maskSecret;
pub const randomHex = secret.randomHex;
pub const sha256Hex = secret.sha256Hex;

pub const nullableReal = row.nullableReal;
pub const nullableBool = row.nullableBool;
pub const normalizeCode = row.normalizeCode;

pub const contains = text.contains;

test {
    std.testing.refAllDecls(@This());
    _ = json;
    _ = time;
    _ = secret;
    _ = row;
    _ = text;
}
