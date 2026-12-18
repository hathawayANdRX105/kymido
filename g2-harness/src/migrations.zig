//! Harness 私有 SQLite 的 schema 清单。
//!
//! SQL 文件在 `migrations/` 目录，本清单是 `src/migrations.zig`。
//! 文件是最终表结构，由运行完整迁移后的库 dump 而来，不含 ALTER。
//! 版本号由 `src/storage/storage.zig` 的 `PRAGMA user_version` 管理。
//! 空库按顺序应用这里的全部文件并记到当前版本，其它版本一律拒绝，需重建库。
//! 该库与业务库分离，不参与 `pkg/<business>/src/migrations/` 的业务迁移账本。

/// 会话历史基线：工作区、会话、条目树、历史标记及其索引。
pub const sessions = @embedFile("migrations/0001_sessions.sql");

/// 压缩归档快照表。
pub const session_archives = @embedFile("migrations/0002_session_archives.sql");

/// provider profile、模型能力与单实例选择。
pub const model_profiles = @embedFile("migrations/0003_model_profiles.sql");
