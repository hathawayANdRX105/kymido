-- 请求头默认预设：kind=channels.headers，body 是 JSON 对象文本（header 名 → 值）。
-- 只补缺的种子（按 name 判重），同名被用户改过/删过都不会再回来。
-- 内容来源：ferrite 内置 api_header_presets（0021/0023 的 claude-code / codex-cli /
-- opencode，npm 实测 2026-10-07）与 Antigravity 官方出站 UA（antigravity/hub，
-- 2026-12-21 实抓 2.42.0 / CL 1047352452）。Kymido = 后端默认出站请求头
--（user-agent，见 g1_model_request.upstream.DEFAULT_USER_AGENT），不可解锁编辑。
-- 旧种子的「Kymido 默认」由上面 IN 判重升级为「Kymido」。
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.headers', 'Kymido', '{"user-agent":"kymido/0.1"}', 'headers',
       strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.headers' AND name IN ('Kymido', 'Kymido 默认'));
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.headers', 'Claude Code',
       '{"user-agent":"claude-cli/2.1.292 (external, cli)","anthropic-version":"2023-06-01","x-app":"cli"}',
       'headers', strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.headers' AND name = 'Claude Code');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.headers', 'Codex',
       '{"user-agent":"codex_cli_rs/0.160.1","originator":"codex_cli_rs"}',
       'headers', strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.headers' AND name = 'Codex');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.headers', 'opencode',
       '{"user-agent":"opencode/1.18.35","anthropic-version":"2023-06-01"}',
       'headers', strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.headers' AND name = 'opencode');
INSERT INTO presets (kind, name, body, format, created_at, updated_at)
SELECT 'channels.headers', 'Antigravity',
       '{"user-agent":"antigravity/hub/2.42.0 (aidev_client; os_type=windows; arch=amd64; cl=1047352452)"}',
       'headers', strftime('%Y-%m-%dT%H:%M:%SZ','now'), ''
WHERE NOT EXISTS (SELECT 1 FROM presets WHERE kind = 'channels.headers' AND name = 'Antigravity');
