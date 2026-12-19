-- 通用配置预设账本。
-- kind 区分预设种类，format 只描述负载形态，body 保存文本或 JSON 文本。

-- presets：可复用的文本与结构化配置预设。
CREATE TABLE IF NOT EXISTS presets (
    key        INTEGER PRIMARY KEY AUTOINCREMENT, -- 自增数字 key
    kind       TEXT NOT NULL,                -- 预设种类（如 aliases.description、channels.headers）
    name       TEXT NOT NULL,                -- 预设名称（管理面展示）
    body       TEXT NOT NULL DEFAULT '',     -- 预设负载：文本或 JSON 文本
    format     TEXT NOT NULL DEFAULT 'text', -- 负载形态：text | headers | json | options
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT ''
);
