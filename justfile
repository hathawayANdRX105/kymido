# kymido 的日常命令。
# 后端：Python（pkgs/，入口 mobile.main）；前端在 apps/mobile/web（共享源码在 ui/）。

default:
    @just --list

# ── Python 后端（pkgs/） ──────────────────────────────────

# 安装/同步 Python 依赖到 pkgs/.deps。
py-deps:
    python3 -m pip install --only-binary=:all: --target pkgs/.deps aiohttp pytest ty

# 类型检查（Astral ty，二进制在 pkgs/.deps/bin/ty）。
py-check:
    cd pkgs && .deps/bin/ty check --extra-search-path .deps

# 运行全部后端测试（可附加 pytest 参数）。
py-test *args:
    cd pkgs && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/ {{args}}

# 同 py-test：默认测试命令。
test *args:
    cd pkgs && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/ {{args}}

# 本地运行单进程 Python 后端（监听地址可用 KYMIDO_LISTEN 覆盖）。
run *args:
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=pkgs:pkgs/.deps KYMIDO_JWT_SECRET=${KYMIDO_JWT_SECRET:-kymido-dev-secret} python3 -m mobile.main {{args}}

# 开发入口：Python 后端 + 前端 dev 服务器 + 随机演示数据（需要 pnpm）。
dev:
    ./apps/mobile/mobile.sh

# ── 前端（apps/mobile/web + ui/） ─────────────────────────

# 前端类型检查。
web-check:
    pnpm -C apps/mobile/web check

# 前端测试。
web-test:
    pnpm -C apps/mobile/web test

# 构建前端到 apps/mobile/web/dist。
web-build:
    pnpm -C apps/mobile/web build
