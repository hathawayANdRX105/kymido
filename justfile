# kymido 的日常命令。
# 语言选择：`just`——支持空格、`.zig-cache` 依赖、以及真正的 shebang 配方。
#
# 产品：kymido-mobile（单进程：一个 HTTP 监听承接管理面 + Harness + 内嵌 gateway）。

default:
    @just --list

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

# 本地运行（单进程后端；监听地址可用 KYMIDO_LISTEN 覆盖）。
run *args:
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

# 开发入口：单进程后端 + 前端 dev 服务器 + 随机演示数据（需要 pnpm）。
dev:
    ./apps/mobile/mobile.sh

# 单独构建移动端入口（apps/mobile 自己的 build.zig）。
mobile *args:
    cd apps/mobile && zig build {{args}}
