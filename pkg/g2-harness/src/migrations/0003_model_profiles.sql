-- Harness 拥有的 provider profile、模型能力与单实例选择。
-- API 密钥只保存在 0600 文件内，profile 目录投影不包含密钥。

-- harness_profiles：provider 连接与凭据，keys 和 headers 为 JSON，密钥只留在本 0600 私有文件。
CREATE TABLE IF NOT EXISTS harness_profiles (
    profile_key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    channel_type TEXT NOT NULL,
    base_url TEXT NOT NULL,
    keys_json TEXT NOT NULL DEFAULT '[]',
    headers_json TEXT NOT NULL DEFAULT '{}',
    icon TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

-- harness_models：每个 profile 下的模型能力行，保存上下文窗口、输出上限、effort、多模态与 configured 标记。
CREATE TABLE IF NOT EXISTS harness_models (
    profile_key TEXT NOT NULL REFERENCES harness_profiles(profile_key) ON DELETE CASCADE,
    model TEXT NOT NULL,
    alias TEXT NOT NULL DEFAULT '',
    context_window INTEGER NOT NULL DEFAULT 128000,
    output_max INTEGER NOT NULL DEFAULT 0,
    efforts_json TEXT NOT NULL DEFAULT '["low"]',
    supports_text INTEGER NOT NULL DEFAULT 1,
    supports_vision INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL, configured INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (profile_key, model)
);

-- harness_selection：单实例选择行，id 固定为 1，保存当前 profile、模型与 thinking 档位。
CREATE TABLE IF NOT EXISTS harness_selection (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    profile_key TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    thinking TEXT NOT NULL DEFAULT 'off',
    updated_at INTEGER NOT NULL
);
