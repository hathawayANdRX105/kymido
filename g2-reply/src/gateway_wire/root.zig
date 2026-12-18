//! gateway_wire —— 网关控制契约词汇的模块根。
//!
//! 记录词汇的正本在 `../gateway/core/records*`（mi-gateway 源码镜像）。
//! 本文件只负责把 records 暴露成 reply 的 `records` 命名空间，并导出
//! `gate_terms`（计价词汇子集）；线上形状类型由 `gateway_control_wire`
//! 模块提供。
//!
//! 本模块 std-only：不得 import `db` / `core` / `dto` 等本仓其它层。
//! `gateway_catalog.zig` 与 `gateway_control_transport.zig` 通过
//! `@import("gateway_wire")` 拿到同一份记录与线上形状类型；模块内只做
//! 别名提升，类型身份来自 `../gateway/` 的源码镜像，与数据面一致。

const std = @import("std");

/// 记录词汇（渠道 / 路由单元 / 身份 / 用量），直接取数据面源码。
pub const records = @import("gateway_core").records;

/// 计价词汇子集：只保留控制面读取的 `PriceRow` 与换算常量。
pub const gate = @import("gate_terms.zig");

// ── gateway_core 根命名空间的写端镜像 ─────────────────────────────────
//
// `gateway_catalog.zig` 以 `gateway_core.X` 引用下列名称；逐条别名保持
// 与 mi-gateway `src/core/root.zig` 一致，身份直接来自该模块。

/// 记录启用状态（`status_enabled: u8 = 1` 的镜像）。
pub const status_enabled: u8 = 1;

pub const ChannelRecord = records.ChannelRecord;
pub const RouteUnitRecord = records.RouteUnitRecord;
pub const UserRecord = records.UserRecord;
pub const TokenRecord = records.TokenRecord;
pub const UsageEvent = records.UsageEvent;
pub const DateTime = records.DateTime;
pub const SyncMeta = records.SyncMeta;
// ── gateway_control_wire 模块的写端镜像 ──────────────────────────────
//
// 逐条别名把线上形状类型提升到本模块根，使服务文件里
// `control_wire.CatalogWire` 等写法继续有效（两个命名空间同时指向
// 本模块）。正本是 `../gateway/host/control_wire.zig`（mi-gateway 源码镜像），
// 类型身份因此与数据面一致。
const wire = @import("gateway_control_wire");

pub const CatalogWire = wire.CatalogWire;
pub const TokenWire = wire.TokenWire;
pub const QuotaWire = wire.QuotaWire;
pub const PriceWire = wire.PriceWire;
pub const GrantWire = wire.GrantWire;
pub const GrantPriceWire = wire.GrantPriceWire;
pub const GrantBudgetWire = wire.GrantBudgetWire;

test {
    std.testing.refAllDecls(@This());
}
