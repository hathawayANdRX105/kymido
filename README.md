# kymido

以 **Harness** 为中心的移动端 AI 开发环境：一个可执行文件、多个进程角色，围绕
Agent 运行时、模型请求网关与模型配置管理面组织。

## 运行形态

`kymido-mobile` 是唯一的可执行文件，按 `argv[1]` 分派角色（multicall）：

| 角色 | 职责 | 默认监听 |
|------|------|----------|
| `serve`（默认） | 启动器：拉起并看护下面三个进程 | — |
| `http` | 管理面 HTTP：渠道、别名、探针、目录、预设（`kymido.db`） | `KYMIDO_LISTEN` = `127.0.0.1:3000` |
| `harness` | Harness HTTP：会话、对话流（SSE）、工作区、模型选择（`sessions.db`） | `KYMIDO_HARNESS_LISTEN` = `127.0.0.1:3001` |
| `gateway` | 模型请求网关：协议桥、选路、转发、计量（`/v1…`） | `GATEWAY_LISTEN` = `127.0.0.1:3002` |

三个角色是**独立进程**，互不干扰；`serve` 用 `pidfd` + `poll` 事件等它们退出
（不是轮询），退出即重启（失联重启），收到 SIGINT/SIGTERM 时收掉全部子进程。

> 启动进程用 `std.process.spawn`；线程用 `std.Thread.spawn`。

## 模型请求链路

```
harness ──OpenAI 兼容──▶ gateway (/v1) ──协议桥/选路/重试──▶ 渠道 ──▶ 上游
                                ▲
                渠道/别名配置（管理面 /api/channel、/api/models）
```

- 渠道与别名只在管理面配置（「渠道」「别名」页面）。
- Harness 每 5 秒同步一次网关目录（`GET /api/gateway/catalog`），把可路由的公开
  模型名映射成内置的「本地网关」profile，`base_url` 指向本地 `/v1`。
- 网关对 harness 是 OpenAI 兼容入口；上游可以是不同协议（由网关协议桥转换）。

## 目录结构

```
pkg/
  g0-core/           基础层：config / db / http 管线 / route / dto / helper / mi-http 镜像
  g1-bootstrap/      进程启动配置
  g1-gateway/        网关引擎（纯引擎，只依赖 g0 的 http_serve）
  g2-reply/          模型请求管理面：渠道、别名、探针、目录、控制面
  g2-presets/        模型预设
  g2-harness/        Harness 包：src/（Harness 本体）、tests、benchmark、integration/grep
apps/mobile/         移动端产品：multicall 入口 + 前端控制台（web/）
ui/                  前端共享层（kit / theme / shell / router / pages …）
tests/               根测试与 wire fixtures
scripts/             本地种子与校验脚本
config/              .node-version
zig-pkg/             本机离线依赖缓存（不提交）
```

分层：`apps` 装配；`g2` 业务域可依赖 `g1`/`g0`；`g1` 可依赖 `g0`（同层例外须在
`build.zig.zon` 声明）；`g0` 是底层，不依赖任何业务包。

## 构建

需要：

- **Zig 0.17.1**
- **Node 24**（见 `config/.node-version`）与 **pnpm 11**（前端）

仓库根构建（全部包与产品）：

```sh
zig build -Dengine=sqlite -Dapp=mobile            # 产物在 zig-out/bin/kymido-mobile
zig build -Dengine=sqlite -Dapp=mobile -Doptimize=ReleaseFast
```

移动端入口也可以单独构建（`apps/mobile` 是它自己的 zig 项目）：

```sh
cd apps/mobile && zig build                      # 产物在 apps/mobile/zig-out/bin/kymido-mobile
```

存储端只有 SQLite（嵌入式）。依赖（httpx）由 `build.zig.zon` 声明；可用
`zig build --fetch` 预拉取，或用 `zig-pkg/` 本地缓存离线构建。

## 运行

```sh
just dev            # 等价于 ./apps/mobile/mobile.sh：起三个后端进程 + 前端 dev 服务器
# 或手动：
export KYMIDO_JWT_SECRET=dev-secret
export KYMIDO_DATA_DIR=$HOME/.kymido
export KYMIDO_HARNESS_DATA_DIR=$HOME/.kymido-harness
./zig-out/bin/kymido-mobile            # serve：启动器
```

常用环境变量：

| 变量 | 作用 | 默认 |
|------|------|------|
| `KYMIDO_LISTEN` | 管理面监听地址 | `127.0.0.1:3000` |
| `KYMIDO_HARNESS_LISTEN` | Harness 监听地址 | `127.0.0.1:3001` |
| `GATEWAY_LISTEN` | 网关监听地址 | `127.0.0.1:3002` |
| `GATEWAY_CONTROL_TOKEN` | 管理面 ↔ 网关控制面令牌（不设则启动器随机生成） | — |
| `GATEWAY_RELOAD_SECS` | 网关目录重载间隔（秒） | `2`（启动器注入） |
| `KYMIDO_DATA_DIR` | 管理面数据库目录（`kymido.db`） | `.kymido` |
| `KYMIDO_HARNESS_DATA_DIR` | Harness 数据目录（`sessions.db`） | `.kymido-harness` |
| `KYMIDO_JWT_SECRET` | JWT 密钥（认证接入前也必须非空） | — |

## 测试

```sh
just test                    # zig build test
just test-module harness     # 单个模块（api/db/core/harness/contract）
```

## 开发说明

- 前端在 `apps/mobile/web`（Vite + Svelte；共享源码在 `ui/`）。
- 本地认证目前是单用户桩（无登录页）；公开版会替换为真正的认证。
- 草稿阶段的遗留清理项见 `EXTRACTION-NOTES.md`。

## License

TODO（尚未选定）。
