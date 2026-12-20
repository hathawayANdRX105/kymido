# kymido

以 **Harness** 为中心的移动端 AI 开发环境：单进程移动端应用，围绕 Agent 运行时、
模型请求网关（内嵌）与模型域管理面组织。

## 运行形态

`kymido-mobile` 是唯一的可执行文件，也是**单进程**：一个 HTTP 监听（`KYMIDO_LISTEN`，
默认 `127.0.0.1:3000`）按路径承接全部请求：

| 路径 | 职责 | 数据 |
|------|------|------|
| `/api/channel`、`/api/models`、`/api/monitor`、`/api/log`、`/api/presets` | 模型域管理面（渠道 / combo / 价格 / 探针 / 用量 / 预设） | `server/models.db` |
| `/api/harness/*` | Harness：会话、对话流（NDJSON）、工作区 | `harness/sessions.db` |
| `/v1…`、`/v1beta*`、`/healthz` | 内嵌 gateway：协议桥、选路、转发、计量 | 同进程 `models.db` 目录与用量 |

不再拉起子进程，也没有 `/api/gateway/*` 控制面 HTTP：目录由管理面同进程直接
构建给内嵌 gateway，结算事件直接写回 `usage_logs`。

## 模型请求链路

```
harness（g2-harness-runtime） ──同进程 gateway.router.dispatch──▶ 内嵌 gateway 引擎
                                                                  │ 协议桥/选路/重试
                                                                  ▼
                                                     渠道 / combo ──▶ 上游
```

- 渠道、combo（`api_models` 别名行与 routing）只在管理面配置（「渠道」「combo」页面）。
- Harness 每个 turn 只携带模型名、thinking 与 context window；模型请求直接调用
  同进程 gateway router，不经过本机端口。
- 网关对 harness 是 OpenAI 兼容入口；上游可以是不同协议（由网关协议桥转换，
  含跨协议流式转换）。

## 目录结构

```
src/ 下每个目录都是根构建里的一个 **module**（不再有各自独立的 build.zig / build.zig.zon）；
外部依赖只在根 `build.zig.zon` 声明，各模块实例由根 `build.zig` 统一装配：

```
src/
  g0-core/           框架 + 共享契约：config / route / dto / helper / harness_types
  g0-db/             数据库引擎、连接池与迁移执行器
  g0-http/           HTTP serve / pipeline / router / vendored mi-http
  g0-gateway/        内嵌 gateway 引擎（协议、路由、计费、转发）
  g1-harness-context/      上下文压缩能力
  g1-harness-storage/      会话存储（SQLite + zstd 归档）
  g1-harness-tools/        内置工具 + PlatformProfile + ToolsetBuilder/UsagePreset + grep 集成
  g1-model-request/        模型请求实现（编码、SSE、调用网关）
  g2-model/          模型管理面：渠道、combo、价格、探针、用量、目录、catalog wire
  g2-presets/        模型预设
  g2-harness-runtime/      Agent 状态机、Scheduler、Host Runtime、workspace
  g3-router/              业务路由设置与 HTTP/NDJSON 适配（Harness API）
  g3-config/              配置聚合（进程、认证、Harness、gateway 参数）
  g3-migration/           数据库迁移编排入口
apps/mobile/         移动端产品入口源码 + 前端控制台（web/）；由根构建产出
ui/                  前端共享层（kit / theme / shell / router / pages …）
tests/               根测试与 wire fixtures
scripts/             本地种子与校验脚本
config/              .node-version
zig-pkg/             本机离线依赖缓存（不提交）
```

分层：`apps` 装配；`g3` 集成/路由/配置/迁移可依赖 `g2`/`g1`/`g0`；`g2` 业务与编排可依赖 `g1`/`g0`；
`g1` 基础能力可依赖 `g0`；`g0` 是底层框架与共享契约，不依赖任何业务包。`g2-harness-runtime`
通过 `core.harness_types.ModelFactory` 注入模型请求实现；模型请求在 `g1-model-request`，渠道/combo 与请求策略由 `g2-model` 管理；gateway 引擎作为底层请求协议放在 `g0-gateway`，与 g0-db / g0-http 并列。

## 构建

需要：

- **Zig 0.17.1**
- **Node 24**（见 `config/.node-version`）与 **pnpm 11**（前端）

仓库根构建（全部包与产品）：

```sh
zig build -Dengine=sqlite -Dapp=mobile            # 产物在 zig-out/bin/kymido-mobile
zig build -Dengine=sqlite -Dapp=mobile -Doptimize=ReleaseFast
```

移动端产品也由同一个根构建产出（没有单独的 apps/mobile/build.zig）：

```sh
zig build -Dengine=sqlite -Dapp=mobile --prefix .kymido/dev/run-7448/zig-out
```

存储端只有 SQLite（嵌入式）。依赖（httpx）由 `build.zig.zon` 声明；可用
`zig build --fetch` 预拉取，或用 `zig-pkg/` 本地缓存离线构建。

## 运行

```sh
just dev            # 等价于 ./apps/mobile/mobile.sh：单进程后端 + 前端 dev 服务器
# 或手动：
export KYMIDO_JWT_SECRET=dev-secret
export KYMIDO_DATA_DIR=$HOME/.kymido       # 统一数据根目录
./zig-out/bin/kymido-mobile
```

常用环境变量：

| 变量 | 作用 | 默认 |
|------|------|------|
| `KYMIDO_LISTEN` | 单进程监听地址（管理面 + Harness + 内嵌 gateway） | `127.0.0.1:3000` |
| `KYMIDO_DATA_DIR` | 统一数据根目录：管理面 `server/models.db`，Harness `harness/sessions.db` | `.kymido` |
| `KYMIDO_JWT_SECRET` | JWT 密钥（认证接入前也必须非空） | — |
| `GATEWAY_RELOAD_SECS` | 内嵌网关目录重载间隔（秒） | `2` |

## 测试

```sh
just test                    # zig build test
just test-module harness     # 单个模块（api/db/core/harness/contract）
```

## 开发说明

- 前端在 `apps/mobile/web`（Vite + Svelte；共享源码在 `ui/`）。
- 本地认证目前是单用户桩（无登录页）；公开版会替换为真正的认证。

## License

TODO（尚未选定）。
