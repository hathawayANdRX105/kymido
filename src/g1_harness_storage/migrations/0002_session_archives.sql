-- 压缩归档快照表。
-- v2 的 archived_at 只是标记，归档在这里记录压缩结果。

-- session_archives：归档快照，记录 entries 压缩后的文件元数据。
CREATE TABLE IF NOT EXISTS session_archives (
    session_id     INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    codec          TEXT NOT NULL,
    entry_count    INTEGER NOT NULL,
    raw_bytes      INTEGER NOT NULL,
    archived_bytes INTEGER NOT NULL,
    sha256         TEXT NOT NULL,
    file_path      TEXT NOT NULL,
    created_at     INTEGER NOT NULL
);
