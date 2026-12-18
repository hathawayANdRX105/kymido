#!/usr/bin/env bash
# dev.sh — `just dev` 的实体：构建 sqlite 后端并启动，注入随机展示数据，再启 dev 前端。
# 每次启动一个独立会话：server/harness 数据库、构建输出和端口锁都在会话目录里，
# 并行会话不会互相删库或抢端口。KYMIDO_DEV_SESSION 复用固定会话。
# 启动必须同时包含前后端。
set -euo pipefail

export KYMIDO_JWT_SECRET="${KYMIDO_JWT_SECRET:-kymido-dev-secret-do-not-use-in-production}"

REPO_ROOT="$(pwd -P)"
SESSION_NAME="${KYMIDO_DEV_SESSION:-run-${BASHPID}}"
SESSION_ROOT="${KYMIDO_DEV_ROOT:-${REPO_ROOT}/.kymido/dev}/${SESSION_NAME}"
mkdir -p "${SESSION_ROOT}"

# 会话锁：同一会话名不能被两个后端同时使用；进程退出时自动释放。
exec {SESSION_LOCK}>"${SESSION_ROOT}/.lock"
if ! flock -n "${SESSION_LOCK}"; then
    echo "[dev] session '${SESSION_NAME}' is already running; set KYMIDO_DEV_SESSION to another name." >&2
    exit 1
fi

DB_DIR="${SESSION_ROOT}/server"
DB_FILE="${DB_DIR}/kymido.db"
BUILD_PREFIX="${SESSION_ROOT}/zig-out"
BACKEND_BIN="${BUILD_PREFIX}/bin/kymido-mobile"
BACKEND_LOG="${SESSION_ROOT}/backend.log"
export KYMIDO_DATA_DIR="${DB_DIR}"
export KYMIDO_HARNESS_ENABLED="${KYMIDO_HARNESS_ENABLED:-true}"
export KYMIDO_HARNESS_DATA_DIR="${KYMIDO_HARNESS_DATA_DIR:-${SESSION_ROOT}/harness}"
# 并发会话上限：dev 是测试环境，默认放开到 128。
export KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS="${KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS:-128}"
mkdir -p "${DB_DIR}" "${KYMIDO_HARNESS_DATA_DIR}"

# 端口取号：随机端口 + 进程持有的 flock。锁在进程退出前不释放，
# 并行会话不会在“检查空闲”和“真正监听”之间抢到同一个端口。
PORT_LOCK_DIR="${SESSION_ROOT}/ports"
mkdir -p "${PORT_LOCK_DIR}"
pick_free_port() { # $1=优先端口（可选）；结果写入 REPLY
    local preferred="${1:-}"
    local attempts=10 port fd
    for ((i=1; i<=attempts; i++)); do
        if [ "${i}" = "1" ] && [ -n "${preferred}" ]; then
            port="${preferred}"
        else
            port=$((30000 + RANDOM % 31000))
        fi
        exec {fd}>"${PORT_LOCK_DIR}/${port}.lock"
        if flock -n "${fd}" && ! ss -ltn 2>/dev/null | grep -q ":${port} "; then
            REPLY="${port}"
            return 0
        fi
        exec {fd}>&-
    done
    return 1
}

echo "[dev] building backend (sqlite) ..."
zig build -Dengine=sqlite -Dapp=mobile --prefix "${BUILD_PREFIX}"

if [ "${KYMIDO_DEV_RESET:-1}" = "1" ]; then
    # 只清空本会话的库；每次启动仍是全新随机数据，首个注册用户为 root。
    rm -f "${DB_FILE}" "${DB_FILE}-wal" "${DB_FILE}-shm"
fi

SMTP_PORT_FILE=$(mktemp)
SMTP_CAPTURE_FILE=$(mktemp)
SMTP_PID=""
WATCH_PID=""
BACKEND_PID=""
cleanup() {
  [ -n "${BACKEND_PID}" ] && kill "${BACKEND_PID}" 2>/dev/null || true
  [ -n "${SMTP_PID}" ] && kill "${SMTP_PID}" 2>/dev/null || true
  [ -n "${WATCH_PID}" ] && kill "${WATCH_PID}" 2>/dev/null || true
  rm -f "${SMTP_PORT_FILE}" "${SMTP_CAPTURE_FILE}"
}
trap cleanup EXIT

# Start a local dev-only SMTP capture sink when external SMTP is not configured
# so seed_dev.sh and manual local signup tests exercise the real SMTP flow.
if [ -z "${KYMIDO_SMTP_HOST:-}" ]; then
  node --input-type=module -e "
import net from 'node:net';
import fs from 'node:fs';
const portFile = process.argv[1];
const captureFile = process.argv[2];
const srv = net.createServer((sock) => {
  sock.write('220 dev-smtp.local ESMTP\r\n');
  let buf = '';
  let inData = false;
  let dataLines = [];
  sock.on('data', (chunk) => {
    buf += chunk.toString('utf8');
    while (true) {
      const idx = buf.indexOf('\n');
      if (idx === -1) break;
      const line = buf.slice(0, idx).replace(/\r$/, '');
      buf = buf.slice(idx + 1);
      if (inData) {
        if (line === '.') {
          inData = false;
          const m = dataLines.join('').match(/code is: (\d{6})|验证码为：(\d{6})/);
          if (m) fs.writeFileSync(captureFile, m[1] || m[2]);
          dataLines = [];
          sock.write('250 Ok\r\n');
        } else if (line.length > 0 && /^[A-Za-z0-9+/=]+$/.test(line)) {
          dataLines.push(Buffer.from(line, 'base64').toString('utf8'));
        }
        continue;
      }
      if (/^(EHLO|HELO|MAIL FROM:|RCPT TO:)/i.test(line)) {
        sock.write('250 Ok\r\n');
      } else if (line.toUpperCase() === 'DATA') {
        inData = true;
        dataLines = [];
        sock.write('354 End data with <CR><LF>.<CR><LF>\r\n');
      } else if (line.toUpperCase() === 'QUIT') {
        sock.write('221 Bye\r\n');
        sock.end();
      } else {
        sock.write('250 Ok\r\n');
      }
    }
  });
});
srv.listen(0, '127.0.0.1', () => {
  fs.writeFileSync(portFile, String(srv.address().port));
});
" "${SMTP_PORT_FILE}" "${SMTP_CAPTURE_FILE}" &
  SMTP_PID=$!
  for _ in $(seq 1 30); do
    if [ -s "${SMTP_PORT_FILE}" ]; then break; fi
    sleep 0.1
  done
  export KYMIDO_SMTP_HOST="127.0.0.1"
  export KYMIDO_SMTP_PORT="$(cat "${SMTP_PORT_FILE}")"
  export KYMIDO_SMTP_FROM="noreply@kymido.local"
  export KYMIDO_SMTP_TLS="none"
  export KYMIDO_DEV_SMTP_CAPTURE="${SMTP_CAPTURE_FILE}"
fi

start_backend() {
    local attempt ready
    for attempt in 1 2 3; do
        pick_free_port || { echo "[dev] cannot find a free backend port; aborting." >&2; return 1; }
        BACKEND_PORT="${REPLY}"
        pick_free_port || { echo "[dev] cannot find a free harness port; aborting." >&2; return 1; }
        HARNESS_PORT="${REPLY}"
        pick_free_port || { echo "[dev] cannot find a free gateway port; aborting." >&2; return 1; }
        GATEWAY_PORT="${REPLY}"
        export KYMIDO_LISTEN="127.0.0.1:${BACKEND_PORT}"
        export KYMIDO_HARNESS_LISTEN="127.0.0.1:${HARNESS_PORT}"
        export GATEWAY_LISTEN="127.0.0.1:${GATEWAY_PORT}"
        echo "[dev] starting bootstrap (http ${KYMIDO_LISTEN}, harness ${KYMIDO_HARNESS_LISTEN}, gateway ${GATEWAY_LISTEN}) ..."
        "${BACKEND_BIN}" serve >"${BACKEND_LOG}" 2>&1 &
        BACKEND_PID=$!
        ready=0
        for _ in $(seq 1 60); do
            if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then break; fi
            if [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${BACKEND_PORT}/api/channel?page=1&size=1" -H 'Authorization: Bearer dev' 2>/dev/null)" = "200" ]; then
                ready=1
                break
            fi
            sleep 0.5
        done
        if [ "${ready}" = "1" ]; then
            echo "[dev] backend ready"
            return 0
        fi
        kill "${BACKEND_PID}" 2>/dev/null || true
        wait "${BACKEND_PID}" 2>/dev/null || true
        BACKEND_PID=""
        echo "[dev] backend failed on port ${BACKEND_PORT}; retrying ..." >&2
        tail -n 5 "${BACKEND_LOG}" >&2 || true
    done
    return 1
}
start_backend || { echo "[dev] backend did not become ready; aborting." >&2; exit 1; }

# dev 专用的 harness profile 种子：不在 migrations.zig 清单里，正常应用不会加载。
# 默认指向本机的 wildtoken 代理；key 只从环境读取，不写进仓库。
HARNESS_DEV_SEED="${REPO_ROOT}/pkg/g2-harness/src/migrations/dev_seed.sql"
sed_escape() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }
if [ -f "${HARNESS_DEV_SEED}" ] && command -v sqlite3 >/dev/null 2>&1; then
    echo "[dev] seeding dev harness profile ..."
    DEV_BASE_URL="$(sed_escape "${KYMIDO_DEV_HARNESS_BASE_URL:-http://localhost:3100/v1}")"
    DEV_API_KEY="$(sed_escape "${KYMIDO_DEV_HARNESS_API_KEY:-${WILDTOKEN_API_KEY:-sk-dev}}")"
    DEV_MODEL="$(sed_escape "${KYMIDO_DEV_HARNESS_MODEL:-nemotron-3-ultra}")"
    sed -e "s|__BASE_URL__|${DEV_BASE_URL}|g" \
        -e "s|__API_KEY__|${DEV_API_KEY}|g" \
        -e "s|__MODEL__|${DEV_MODEL}|g" \
        "${HARNESS_DEV_SEED}" | sqlite3 -cmd ".timeout 5000" "${KYMIDO_HARNESS_DATA_DIR}/sessions.db"
fi

echo "[dev] seeding random demo data ..."
./scripts/seed_dev.sh "${BACKEND_PORT}" "${DB_FILE}"

pick_free_port "${FRONTEND_PORT:-}" || { echo "[dev] cannot find a free frontend port; aborting." >&2; exit 1; }
FRONTEND_PORT="${REPLY}"
echo "[dev] session ${SESSION_NAME}"
echo "[dev]   http     http://127.0.0.1:${BACKEND_PORT}  db=${DB_FILE}"
echo "[dev]   console  http://127.0.0.1:${FRONTEND_PORT}"
echo "[dev]   harness  http://127.0.0.1:${HARNESS_PORT}  ${KYMIDO_HARNESS_DATA_DIR}/sessions.db"
echo "[dev]   gateway  http://127.0.0.1:${GATEWAY_PORT}"
# 后端看门狗：Vite 运行期间若后端异常退出，记录日志并在同一端口重启
# （库保留不重置），避免控制台持续 502；前端端口关闭时随之收尾。
if [ "${KYMIDO_DEV_WATCH:-1}" = "1" ]; then
(
  trap 'kill "${BACKEND_PID}" 2>/dev/null || true' EXIT
  trap 'exit 143' TERM INT HUP
  # 先等 Vite 端口监听，避免启动竞速把尚未起来的端口当成已退出。
  # 用 curl 探活：Android 的 ss 在无 netlink 权限时列不出监听端口。
  for _ in $(seq 1 240); do
    curl -s -o /dev/null "http://127.0.0.1:${FRONTEND_PORT}/" && break
    sleep 0.5
  done
  while curl -s -o /dev/null "http://127.0.0.1:${FRONTEND_PORT}/"; do
    if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then
      echo "[dev] backend pid ${BACKEND_PID} exited at $(date +%T); restarting on port ${BACKEND_PORT} ..." >&2
      export KYMIDO_LISTEN="127.0.0.1:${BACKEND_PORT}"
      "${BACKEND_BIN}" serve >>"${BACKEND_LOG}" 2>&1 &
      BACKEND_PID=$!
      restarted=0
      for _ in $(seq 1 60); do
        if ! kill -0 "${BACKEND_PID}" 2>/dev/null; then break; fi
        if [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${BACKEND_PORT}/api/channel?page=1&size=1" -H 'Authorization: Bearer dev' 2>/dev/null)" = "200" ]; then
          restarted=1
          break
        fi
        sleep 0.5
      done
      if [ "${restarted}" = "1" ]; then
        echo "[dev] backend restarted (pid ${BACKEND_PID})" >&2
      else
        echo "[dev] backend restart failed" >&2
      fi
    fi
    sleep 1
  done
) &
  WATCH_PID=$!
fi
cd "${REPO_ROOT}/apps/mobile/web" && VITE_API_TARGET="http://127.0.0.1:${BACKEND_PORT}" VITE_HARNESS_TARGET="http://127.0.0.1:${HARNESS_PORT}" VITE_GATEWAY_TARGET="http://127.0.0.1:${GATEWAY_PORT}" pnpm dev --port "${FRONTEND_PORT}" --strictPort
