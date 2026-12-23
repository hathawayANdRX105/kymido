-- Harness 私有 SQLite 的会话历史基线，保存工作区、会话、条目树与历史标记。
-- 表结构即最终形态，不含 ALTER。

-- workspaces：规范化的工作目录，一个路径一行，会话用 workspace_id 归组。
CREATE TABLE IF NOT EXISTS workspaces (
    id          INTEGER PRIMARY KEY,
    path        TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);

-- sessions：一个会话一行，head_seq 指向活动叶子，next_seq 是下一个可分配的 seq。
CREATE TABLE IF NOT EXISTS sessions (
    id             INTEGER PRIMARY KEY,
    cwd            TEXT,
    created_at     INTEGER NOT NULL,
    updated_at     INTEGER NOT NULL,
    head_branch    TEXT NOT NULL DEFAULT 'main',
    head_epoch     INTEGER NOT NULL DEFAULT 1,
    head_seq       INTEGER,
    next_seq       INTEGER NOT NULL DEFAULT 1,
    title          TEXT,
    archived_at    INTEGER,
    pinned_at      INTEGER,
    last_active_at INTEGER,
    last_stop      TEXT,
    workspace_id   INTEGER REFERENCES workspaces(id) ON DELETE SET NULL
);

-- entries：一个 Part 一行，parent_seq 组成树，记录只追加不删除。
CREATE TABLE IF NOT EXISTS entries (
    session_id   INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    seq          INTEGER NOT NULL,
    parent_seq   INTEGER,
    branch_id    TEXT NOT NULL,
    epoch        INTEGER NOT NULL,
    turn_id      INTEGER NOT NULL,
    kind         TEXT NOT NULL,
    payload      TEXT NOT NULL,
    tool_call_id TEXT,
    -- 消息级 UUIDv7 文本（36 字符）；旧记录为 NULL，只作追踪标识，不参与记录链。
    uuid         TEXT,
    created_at   INTEGER NOT NULL,
    PRIMARY KEY (session_id, seq),
    FOREIGN KEY (session_id, parent_seq) REFERENCES entries(session_id, seq)
);

CREATE INDEX IF NOT EXISTS entries_turn ON entries(session_id, turn_id);

CREATE INDEX IF NOT EXISTS entries_tool ON entries(session_id, tool_call_id) WHERE tool_call_id IS NOT NULL;

-- history_markers：分支与 epoch 切换的审计标记，不参与历史加载。
CREATE TABLE IF NOT EXISTS history_markers (
    session_id   INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    branch_id    TEXT NOT NULL,
    from_epoch   INTEGER NOT NULL,
    to_epoch     INTEGER NOT NULL,
    cutoff_seq   INTEGER,
    boundary     TEXT NOT NULL,
    occurred_at  INTEGER NOT NULL,
    PRIMARY KEY (session_id, branch_id, to_epoch)
);
