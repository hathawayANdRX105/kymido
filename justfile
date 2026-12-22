# kymido 的日常命令。
# 语言选择：`just`——支持空格、`.zig-cache` 依赖、以及真正的 shebang 配方。
#
# 后端：Python 重写在 pkgs/（入口 mobile.main）；前端在 apps/mobile/web（共享源码在 ui/）。

default:
    @just --list

# ── Python 后端（pkgs/） ──────────────────────────────────

# 安装/同步 Python 依赖到 pkgs/.deps。
py-deps:
    python3 -m pip install --only-binary=:all: --target pkgs/.deps aiohttp pytest ty

# 类型检查（Astral ty，二进制在 pkgs/.deps/bin/ty）。
py-check:
    cd pkgs && .deps/bin/ty check --extra-search-path .deps

# 运行 Python 后端测试（可附加 pytest 参数）。
py-test *args:
    cd pkgs && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/ {{args}}

# 本地运行单进程 Python 后端（监听地址可用 KYMIDO_LISTEN 覆盖）。
run *args:
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=pkgs:pkgs/.deps KYMIDO_JWT_SECRET=${KYMIDO_JWT_SECRET:-kymido-dev-secret} python3 -m mobile.main {{args}}

# 开发入口：Python 后端 + 前端 dev 服务器 + 随机演示数据（需要 pnpm）。
dev:
    ./apps/mobile/mobile.sh

# 构建默认（sqlite）风味。
build engine="sqlite":
    zig build -Dengine={{engine}} -Dapp=mobile

# 构建发布二进制。
build-release engine="sqlite":
    zig build -Dengine={{engine}} -Doptimize=ReleaseFast -Dapp=mobile

# 运行所选引擎的全部单元测试。
test engine="sqlite":
    zig build test -Dengine={{engine}}

# 运行某个测试模块（api/db/core/harness/contract）。
test-module module="api" engine="sqlite":
    zig build test-{{module}} -Dengine={{engine}}

# 只运行名称包含给定文本的测试。
test-filter filter engine="sqlite":
    zig build test -Dengine={{engine}} -Dtest-filter={{filter}}

# 本地运行（Zig 旧实现；Python 后端用 `just run`）。
zig-run *args:
    zig build run-dev -- {{args}}

# 检查格式。
fmt:
    zig fmt --check src apps tests build.zig

# 应用格式。
fmt-fix:
    zig fmt src apps tests build.zig

# 构建前端到 apps/mobile/web/dist。
web-build:
    pnpm -C apps/mobile/web build

# 单独构建移动端产品（仍是同一个根构建，模块都在 src/ 下）。
mobile *args:
    zig build -Dapp=mobile {{args}}
