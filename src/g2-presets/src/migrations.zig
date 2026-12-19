//! presets 账本的 SQL 清单。
//! SQL 文件在 `migrations/` 目录，本清单是 `src/migrations.zig`。
//! 账本名与应用顺序由 `src/root.zig` 持有，这里只把版本映射到文件。

const migration = @import("migration");

/// 本域迁移清单，按应用顺序排列。
pub const all = [_]migration.Migration{
    .{ .version = "0001_presets", .sql = @embedFile("migrations/0001_presets.sql") },
};
