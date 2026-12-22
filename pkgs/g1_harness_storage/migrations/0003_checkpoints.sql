-- 状态快照与中间写入：按线程/命名空间寻址。
-- checkpoint_id 是 UUID6 文本，字典序即时间序；最新一帧只看它，不看 ts。

CREATE TABLE IF NOT EXISTS checkpoints (
    thread_id             TEXT NOT NULL,
    checkpoint_ns         TEXT NOT NULL DEFAULT '',
    checkpoint_id         TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    format_version        INTEGER NOT NULL DEFAULT 2,
    ts                      TEXT NOT NULL DEFAULT '',
    checkpoint              TEXT NOT NULL,
    metadata                TEXT NOT NULL,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
);

CREATE INDEX IF NOT EXISTS checkpoints_thread
    ON checkpoints(thread_id, checkpoint_ns, checkpoint_id);

CREATE TABLE IF NOT EXISTS checkpoint_writes (
    thread_id     TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    task_id       TEXT NOT NULL,
    task_path     TEXT NOT NULL DEFAULT '',
    idx           INTEGER NOT NULL,
    channel       TEXT NOT NULL,
    type          TEXT NOT NULL,
    value         TEXT NOT NULL,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

CREATE INDEX IF NOT EXISTS checkpoint_writes_thread
    ON checkpoint_writes(thread_id, checkpoint_ns, checkpoint_id, task_path, task_id, idx);
