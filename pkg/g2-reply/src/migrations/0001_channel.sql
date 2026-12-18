-- 上游提供商连接 channel。
-- 每个上游一行，models 字段把 kymido 别名映射到上游 id。

-- channel：上游渠道，保存地址、密钥数组、模型映射与不透明 settings。
CREATE TABLE IF NOT EXISTS channel (
    key          TEXT PRIMARY KEY,              -- UUID v7，以文本存储
    name         TEXT NOT NULL,
    channel_type TEXT NOT NULL DEFAULT 'openai',
    base_url     TEXT NOT NULL,
    keys         TEXT NOT NULL DEFAULT '[]',    -- 提供商密钥的 JSON 数组
    models       TEXT NOT NULL DEFAULT '[]',    -- JSON 数组：[{alias, upstream}]
    groups       TEXT NOT NULL DEFAULT '[]',    -- 组名的 JSON 数组
    weight       INTEGER NOT NULL DEFAULT 1,
    status       INTEGER NOT NULL DEFAULT 1,    -- 1 启用，0 禁用
    tags         TEXT NOT NULL DEFAULT '{}',    -- 不透明 JSON
    settings     TEXT NOT NULL DEFAULT '{}',    -- 不透明 JSON
    test_model   TEXT,
    remark       TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
