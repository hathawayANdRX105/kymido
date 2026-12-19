-- 渠道可用性与探活历史。

-- monitor_history：渠道探活历史，保存状态、延迟与错误摘要。
CREATE TABLE IF NOT EXISTS monitor_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT, -- 自增数字 key
    channel_key  INTEGER NOT NULL REFERENCES channel(key) ON DELETE CASCADE,
    status       TEXT NOT NULL,                -- 'ok' | 'timeout' | 'error'
    latency_ms   INTEGER NOT NULL DEFAULT 0,   -- 响应延迟
    model        TEXT NOT NULL DEFAULT '',     -- 探活请求的模型
    error_msg    TEXT NOT NULL DEFAULT '',     -- 失败时的错误摘要
    created_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_monitor_channel_time ON monitor_history (channel_key, created_at);
