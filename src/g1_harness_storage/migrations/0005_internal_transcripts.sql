-- 内部压缩会话转录（internal_transcripts）：内部会话的全部 Record 落库留痕。
-- 无论 commit 成败都写一行：失败的内部会话更要能查（审计与排障）。

CREATE TABLE IF NOT EXISTS internal_transcripts (
    transcript_id INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL,
    created_at    INTEGER NOT NULL,
    records       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS internal_transcripts_session
    ON internal_transcripts(session_id, created_at);
