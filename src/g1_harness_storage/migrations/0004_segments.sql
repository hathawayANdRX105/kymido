-- 压缩分段（segments）：内部压缩会话产出的结构化摘要条目。
-- 每条 segment 是一次声明（plan）的一个条目，行属于提交批（segment_id 按提交递增）。

CREATE TABLE IF NOT EXISTS segments (
    session_id  INTEGER NOT NULL,
    segment_id  INTEGER NOT NULL,
    ordinal     INTEGER NOT NULL,
    item_type   TEXT NOT NULL,
    text        TEXT NOT NULL,
    until_id    INTEGER,
    created_at  INTEGER NOT NULL,
    PRIMARY KEY (session_id, segment_id, ordinal)
);

CREATE INDEX IF NOT EXISTS segments_session
    ON segments(session_id, segment_id);
