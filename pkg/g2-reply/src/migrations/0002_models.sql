-- 公开模型目录与旧分组关联结构。
-- 模型元数据、图标与别名路由列已并入基线，分组关联已退役。

-- api_models：公开模型目录，alias 唯一，routing 保存别名路由配置。
CREATE TABLE IF NOT EXISTS api_models (
    key        INTEGER PRIMARY KEY AUTOINCREMENT, -- 自增数字 key
    alias      TEXT NOT NULL UNIQUE,         -- 对外暴露的模型名
    description TEXT NOT NULL DEFAULT '',
    upstream   TEXT NOT NULL,                -- 转发到渠道的真实模型 id
    status     INTEGER NOT NULL DEFAULT 1,   -- 1 公开（出现在网关目录），0 隐藏
    created_at TEXT NOT NULL,
    owner TEXT NOT NULL DEFAULT '',
    api_key TEXT,
    masked_key TEXT NOT NULL DEFAULT '',
    model_type TEXT NOT NULL DEFAULT '',
    base_url TEXT NOT NULL DEFAULT '',
    capabilities TEXT NOT NULL DEFAULT '[]',
    speed REAL NOT NULL DEFAULT 0,
    rating TEXT NOT NULL DEFAULT '{}',
    usage_count INTEGER NOT NULL DEFAULT 0,
    max_tokens INTEGER NOT NULL DEFAULT 0,
    is_vision INTEGER NOT NULL DEFAULT 0,
    is_tool INTEGER NOT NULL DEFAULT 0,
    input_per_1k REAL NOT NULL DEFAULT 0,
    output_per_1k REAL NOT NULL DEFAULT 0,
    multiplier REAL NOT NULL DEFAULT 1,
    context_window INTEGER,
    updated_at TEXT NOT NULL DEFAULT '',
    llm_icon TEXT,
    routing TEXT NOT NULL DEFAULT 'null');

-- api_model_groups：旧模型与分组的关联，已退役（表已删除：它引用了已不存在的 user_groups）。
