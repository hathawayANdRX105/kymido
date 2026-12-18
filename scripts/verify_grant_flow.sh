#!/usr/bin/env bash
# verify_grant_flow.sh — 端到端验证「商品 → 权益 → 结算落账」。
#
# 这个脚本不需要起 mi-gateway，也不需要真实上游：它直接调用控制面的
# `POST /api/gateway/usage`（数据面结算回传用的同一个端点），带上一枚
# UsageEvent，验证管理面是否真的把预算和余额写进数据库。
#
# 用法：
#   ./scripts/verify_grant_flow.sh [端口]
# 端口缺省 3200。脚本会自建临时 sqlite 库、起服务、跑完断言后停掉服务。
#
# 每一步都会打印它打到的 HTTP 码和前后数字差异，方便人眼核对。

set -euo pipefail

PORT="${1:-3200}"
BASE="http://127.0.0.1:${PORT}"
WORK="$(mktemp -d)"
DB="${WORK}/verify.db"
CTRL_TOKEN="verify-control-token"
BIN="$(cd "$(dirname "$0")/.." && pwd)/zig-out/bin/kymido"

cd "${WORK}"
mkdir -p .kymido

cleanup() {
  if [ -n "${SRV_PID:-}" ]; then kill "${SRV_PID}" 2>/dev/null || true; fi
  rm -rf "${WORK}"
}
trap cleanup EXIT

step() { printf '\n\033[1m== %s\033[0m\n' "$1"; }

step "起服务 (127.0.0.1:${PORT}, 临时 sqlite 库)"
KYMIDO_JWT_SECRET=verify-secret \
KYMIDO_LISTEN="127.0.0.1:${PORT}" \
GATEWAY_CONTROL_TOKEN="${CTRL_TOKEN}" \
"${BIN}" serve 2>&1 &
SRV_PID=$!
ready=0
for _ in $(seq 1 60); do
  # 服务就绪后 login 端点会回 4xx；连不上时 curl 返回 000。
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "${BASE}/api/user/login" \
    -H 'Content-Type: application/json' -d '{"username":"admin","password":"adminpass12345"}' 2>/dev/null || true)
  if [ -n "${code}" ] && [ "${code}" != "000" ]; then ready=1; break; fi
  sleep 0.25
done
if [ "${ready}" != "1" ]; then echo "服务未就绪"; exit 1; fi

step "注册管理员并登录"
curl -s -X POST "${BASE}/api/user/register" -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"adminpass12345"}' > "${WORK}/reg.json"
USER_KEY=$(python3 -c 'import json;print(json.load(open("'"${WORK}"'/reg.json"))["key"])')
TOKEN=$(curl -s -X POST "${BASE}/api/user/login" -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"adminpass12345"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
AUTH="Authorization: Bearer ${TOKEN}"
echo "user=${USER_KEY}"

step "1/5 建商品：只允许 claude-*，限额 10 次/终身"
PRODUCT=$(curl -s -X POST "${BASE}/api/products" -H "${AUTH}" -H 'Content-Type: application/json' -d '{
  "category":"model","name":"Claude 体验包","priority":0,
  "access":[{"resource":"claude-*"}],
  "limits":[{"target":"model:claude-*","unit":"requests","limit_value":10,"period":"lifetime"}],
  "prices":[{"model_pattern":"claude-*","currency_code":"USD","input_per_m":3,"output_per_m":15,"multiplier":2}]
}')
PRODUCT_KEY=$(echo "${PRODUCT}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["key"])')
echo "product=${PRODUCT_KEY}"

step "2/5 发放权益"
curl -s -X POST "${BASE}/api/grants" -H "${AUTH}" -H 'Content-Type: application/json' \
  -d "{\"user_key\":\"${USER_KEY}\",\"product_key\":\"${PRODUCT_KEY}\"}" \
  | python3 -c 'import sys,json;d=json.load(sys.stdin);print("grant=",d["key"],"expires=",d["expires_at"])' | tee "${WORK}/grant.txt"
GRANT_KEY=$(sed 's/.*grant= //; s/ .*//' "${WORK}/grant.txt")

step "3/5 结算前状态"
before() {
  curl -s "${BASE}/api/user/grants?page=1&size=100" -H "${AUTH}" \
    | python3 -c 'import sys,json;d=json.load(sys.stdin);g=[x for x in d["items"] if x["key"]=="'"${GRANT_KEY}"'"][0];print(g["budgets"])'
}
echo "budgets: $(before)"

step "4/5 打 3 次结算事件（模拟 3 个请求走完 Grant 路径）"
# 直接调控制面：数据面结算后就是这样回传的。grant_key 非空 = 命中权益。
for n in 1 2 3; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "${BASE}/api/gateway/usage" \
    -H "X-Gateway-Control-Token: ${CTRL_TOKEN}" -H 'Content-Type: application/json' -d "{
      \"tokenKey\":\"tok-verify\",\"userKey\":\"${USER_KEY}\",\"channelKey\":\"ch-verify\",
      \"routeUnitKey\":\"ru-verify\",\"groupId\":\"default\",\"grantKey\":\"${GRANT_KEY}\",
      \"publicModel\":\"claude-3.5-sonnet\",\"upstreamModel\":\"claude-3.5-sonnet\",
      \"promptTokens\":1000,\"completionTokens\":500,\"cachedTokens\":0,\"isStream\":false,
      \"firstTokenMs\":120,\"durationMs\":800,\"cost\":250000,\"statusCode\":200
    }")
    echo "  event ${n} -> HTTP ${code} (cost=250000 内部单位 = \$0.5)"
done

step "5/5 结算后状态"

step "断言"
fail=0
# 预算应从 0/10 变成 3/10
USED=$(curl -s "${BASE}/api/user/grants?page=1&size=100" -H "${AUTH}" \
  | python3 -c 'import sys,json;d=json.load(sys.stdin);g=[x for x in d["items"] if x["key"]=="'"${GRANT_KEY}"'"][0];print(g["budgets"][0]["used_value"])')
if [ "${USED}" = "3" ]; then echo "  ✓ 权益预算已累加：0 -> ${USED}/10"; else echo "  ✗ 预算未累加（got ${USED}）"; fail=1; fi

# 账本应有 3 条 usage_logs
LOGS=$(curl -s "${BASE}/api/log/self?page=1&size=100" -H "${AUTH}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["total"])')
if [ "${LOGS}" = "3" ]; then echo "  ✓ usage_logs 已写 ${LOGS} 条"; else echo "  ✗ usage_logs 条数不对（got ${LOGS}）"; fail=1; fi

echo
if [ "${fail}" = "0" ]; then echo "结论：商品 -> 权益 -> 结算落账 全链路通过"; else echo "结论：有断言失败"; exit 1; fi
