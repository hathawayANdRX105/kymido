-- dev-only：由 apps/dev/dev.sh 通过 sqlite3 执行。
-- 不在 migrations.zig 的清单里，正常应用永远不会加载它。
-- 占位符由 dev.sh 用环境变量替换：
--   __BASE_URL__  KYMIDO_DEV_HARNESS_BASE_URL（默认本机 wildtoken 代理）
--   __API_KEY__   KYMIDO_DEV_HARNESS_API_KEY（默认读环境的 WILDTOKEN_API_KEY，绝不写进仓库）
--   __MODEL__     KYMIDO_DEV_HARNESS_MODEL（默认 nemotron-3-ultra，也可选 flint-v1.1）
-- 已存在同名 profile/模型/选择时保持不动，UI 里的修改优先。

INSERT OR IGNORE INTO harness_profiles
    (profile_key, name, channel_type, base_url, keys_json, headers_json, icon, created_at, updated_at)
VALUES
    ('harness:dev', 'Dev', 'openai', '__BASE_URL__', '["__API_KEY__"]', '{}', '',
     unixepoch('subsec') * 1000, unixepoch('subsec') * 1000);

INSERT OR IGNORE INTO harness_models
    (profile_key, model, alias, context_window, output_max, efforts_json, supports_text, supports_vision, configured, created_at, updated_at)
VALUES
    ('harness:dev', 'nemotron-3-ultra', 'nemotron-3-ultra', 128000, 8192, '["low","medium","high"]', 1, 0, 1,
     unixepoch('subsec') * 1000, unixepoch('subsec') * 1000),
    ('harness:dev', 'flint-v1.1', 'flint-v1.1', 128000, 8192, '["low","medium","high"]', 1, 0, 1,
     unixepoch('subsec') * 1000, unixepoch('subsec') * 1000);

INSERT OR IGNORE INTO harness_selection (id, profile_key, model, thinking, updated_at)
VALUES (1, 'harness:dev', '__MODEL__', 'off', unixepoch('subsec') * 1000);
