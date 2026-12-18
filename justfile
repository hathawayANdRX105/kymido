# kymido 的日常命令。
# 语言选择：`just`——支持空格、`.zig-cache` 依赖、以及真正的 shebang 配方。
#
# 产品：kymido-mobile（一个可执行文件，多角色：
#   serve 启动器 / http 管理面 / harness Harness HTTP / gateway 模型网关）。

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

# 本地运行（启动器会拉起 http / harness / gateway 三个进程）。
# 端口可用 KYMIDO_LISTEN / KYMIDO_HARNESS_LISTEN / GATEWAY_LISTEN 覆盖。
run *args:
    zig build run-dev -- {{args}}

# 检查格式。
fmt:
    zig fmt --check pkg/g0-core pkg/g1-bootstrap pkg/g1-gateway pkg/g2-harness pkg/g2-reply pkg/g2-presets apps tests build.zig

# 应用格式。
fmt-fix:
    zig fmt pkg/g0-core pkg/g1-bootstrap pkg/g1-gateway pkg/g2-harness pkg/g2-reply pkg/g2-presets apps tests build.zig

# 构建前端到 apps/mobile/web/dist。
web-build:
    pnpm -C apps/mobile/web build

# 开发入口：三个后端进程 + 前端 dev 服务器 + 随机演示数据（需要 pnpm）。
dev:
    ./apps/mobile/mobile.sh

# 单独构建移动端入口（apps/mobile 自己的 build.zig）。
mobile *args:
    cd apps/mobile && zig build {{args}}

# 兼容旧名字。
dev-web: dev
