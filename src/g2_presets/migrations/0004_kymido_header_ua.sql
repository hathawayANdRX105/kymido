-- Kymido 请求头预设升级：0003 早期版本种的是空对象 {}（透传），后来自 0.1 起后端
-- 出站带默认 UA（g1_model_request.upstream.DEFAULT_USER_AGENT）。Kymido 预设在 UI
-- 里始终锁定不可编辑，旧库的 {} 或旧名「Kymido 默认」都可安全就地升级。
UPDATE presets SET body = '{"user-agent":"kymido/0.1"}'
WHERE kind = 'channels.headers' AND name IN ('Kymido', 'Kymido 默认') AND body IN ('{}', '');
UPDATE presets SET name = 'Kymido'
WHERE kind = 'channels.headers' AND name = 'Kymido 默认';
