-- 结构化上下文 section（context_sections）：内部压缩会话定稿的结构化产物。
-- 每个 (session_id, until_id, section) 一行：一次检查点的某个 section，
-- text 是 markdown bullet 定稿，refs 是该段校验通过的 [seq=N]/[focus=K] 引用 JSON。

CREATE TABLE IF NOT EXISTS context_sections (
    session_id  INTEGER NOT NULL,
    until_id    INTEGER NOT NULL,
    section     TEXT NOT NULL,
    text        TEXT NOT NULL,
    refs        TEXT NOT NULL,
    created_at  INTEGER NOT NULL,
    PRIMARY KEY (session_id, until_id, section)
);

CREATE INDEX IF NOT EXISTS context_sections_session
    ON context_sections(session_id, until_id);
