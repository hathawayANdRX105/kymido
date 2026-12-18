//! reply 业务的 relay 账本 SQL 清单。
//! SQL 文件在 `migrations/` 目录，本清单是 `src/migrations.zig`。
//! 账本名与应用顺序由 `src/root.zig` 持有，这里只把版本映射到文件。
//! 2026-12 squash：ALTER 已合并进 CREATE，账本从基线重新起算，旧库必须重建。

const migration = @import("migration");

/// relay 域迁移清单，按应用顺序排列。
pub const all = [_]migration.Migration{
    .{ .version = "0001_channel", .sql = @embedFile("migrations/0001_channel.sql") },
    .{ .version = "0002_models", .sql = @embedFile("migrations/0002_models.sql") },
    .{ .version = "0004_monitor", .sql = @embedFile("migrations/0004_monitor.sql") },
    .{ .version = "0005_prices", .sql = @embedFile("migrations/0005_prices.sql") },
    .{ .version = "0006_usage", .sql = @embedFile("migrations/0006_usage.sql") },
};
