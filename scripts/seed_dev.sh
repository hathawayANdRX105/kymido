#!/usr/bin/env bash
# seed_dev.sh — 向本地 kymido 单进程后端（默认 127.0.0.1:3000）注入随机展示数据。
# 每次运行前先清空旧数据目录里的 server/models.db。本地单用户模式没有登录/账号
# （认证桩接受任意 Bearer），脚本用占位令牌 local-dev 调用管理面。
set -euo pipefail

BASE_PORT="${1:-3000}"
BASE="http://127.0.0.1:${BASE_PORT}"
DB_FILE="${2:-.kymido/server/models.db}"
RAND_SUF=$((RANDOM % 90000 + 10000))

# 本地单用户模式：没有登录/账号（auth 由本地桩接受任意 Bearer）。
TOKEN="local-dev"

auth_post() {
  curl -s -w "\n%{http_code}" -X POST "${BASE}$1" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer ${TOKEN}" \
    -d "$2" >/dev/null 2>&1 || true
}

echo "[seed] creating channels ..."
MODELS_LIST='["gpt-4o","claude-3-5-sonnet","gemini-1.5-pro","gpt-4o-mini"]'
for i in 1 2 3 4 5; do
  auth_post "/api/channel" "{\"name\":\"渠道 ${i} (${RAND_SUF})\",\"base_url\":\"https://upstream-${i}.example.com/v1\",\"keys\":[\"sk-live-${RANDOM}${RANDOM}${RANDOM}\"],\"models\":${MODELS_LIST}}"
done >/dev/null 2>&1 || true

echo "[seed] creating models ..."
for i in 1 2 3 4 5; do
  auth_post "/api/models" "{\"name\":\"Model ${i} (${RAND_SUF})\",\"description\":\"演示别名 ${i}：本地开发数据\",\"upstream\":\"https://api-${i}.example.com/v1\",\"model_type\":\"openai\",\"base_url\":\"https://api-${i}.example.com/v1\",\"api_key\":\"sk-test-${RANDOM}${RANDOM}${RANDOM}\"}"
done >/dev/null 2>&1 || true

echo "[seed] creating presets ..."
auth_post "/api/presets" '{"kind":"channels.headers","name":"演示请求头","format":"headers","body":"{\"X-Custom-1\":\"value-1\",\"X-Trace-Id\":\"dev-demo\"}"}'
auth_post "/api/presets" '{"kind":"aliases.description","name":"演示描述","format":"text","body":"用于本地开发演示的模型别名"}'


echo "[seed] dev data ready"
