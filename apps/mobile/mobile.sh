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
DB_FILE="${DB_DIR}/models.db"
HARNESS_DIR="${SESSION_ROOT}/harness"
BUILD_PREFIX="${SESSION_ROOT}/zig-out"
BACKEND_BIN="${BUILD_PREFIX}/bin/kymido-mobile"
BACKEND_LOG="${SESSION_ROOT}/backend.log"
# 一个数据根目录：管理面在 server/，harness 在 harness/（两个独立的库）。
export KYMIDO_DATA_DIR="${SESSION_ROOT}"
export KYMIDO_HARNESS_ENABLED="${KYMIDO_HARNESS_ENABLED:-true}"
# 并发会话上限：dev 是测试环境，默认放开到 128。
export KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS="${KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS:-128}"
mkdir -p "${DB_DIR}" "${HARNESS_DIR}"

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
# 本地开发机可能需要额外的链接参数（Android/Termux：系统库路径与 libc 描述文件）。
# KYMIDO_DEV_ZIG_ARGS="--search-prefix ... --libc ..."，默认为空。
zig build -Dengine=sqlite -Dapp=mobile --prefix "${BUILD_PREFIX}" ${KYMIDO_DEV_ZIG_ARGS:-}

if [ "${KYMIDO_DEV_RESET:-1}" = "1" ]; then
    # 只清空本会话的库；每次启动仍是全新随机展示数据。
    rm -f "${DB_FILE}" "${DB_FILE}-wal" "${DB_FILE}-shm"
fi

cleanup() {
  [ -n "${BACKEND_PID}" ] && kill "${BACKEND_PID}" 2>/dev/null || true
  [ -n "${WATCH_PID}" ] && kill "${WATCH_PID}" 2>/dev/null || true
}
trap cleanup EXIT

start_backend() {
    local attempt ready
    for attempt in 1 2 3; do
        pick_free_port || { echo "[dev] cannot find a free backend port; aborting." >&2; return 1; }
        BACKEND_PORT="${REPLY}"
        export KYMIDO_LISTEN="127.0.0.1:${BACKEND_PORT}"
        echo "[dev] starting single-process backend (http ${KYMIDO_LISTEN}) ..."
        "${BACKEND_BIN}" >"${BACKEND_LOG}" 2>&1 &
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

echo "[dev] seeding random demo data ..."
./scripts/seed_dev.sh "${BACKEND_PORT}" "${DB_FILE}"

pick_free_port "${FRONTEND_PORT:-}" || { echo "[dev] cannot find a free frontend port; aborting." >&2; exit 1; }
FRONTEND_PORT="${REPLY}"
echo "[dev] session ${SESSION_NAME}"
echo "[dev]   backend  http://127.0.0.1:${BACKEND_PORT}  models=${DB_FILE}  sessions=${HARNESS_DIR}/sessions.db"
echo "[dev]   console  http://127.0.0.1:${FRONTEND_PORT}"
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
      "${BACKEND_BIN}" >>"${BACKEND_LOG}" 2>&1 &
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
cd "${REPO_ROOT}/apps/mobile/web" && VITE_API_TARGET="http://127.0.0.1:${BACKEND_PORT}" pnpm dev --port "${FRONTEND_PORT}" --strictPort
