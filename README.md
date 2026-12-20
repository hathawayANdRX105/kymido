# kymido

以 **Harness** 为中心的移动端 AI 开发环境：单进程移动端应用，围绕 Agent 运行时、
内嵌模型请求网关与模型域管理面组织。

## 运行形态

`kymido-mobile` 是唯一的可执行文件，也是**单进程**：一个 HTTP 监听（`KYMIDO_LISTEN`，
默认 `127.0.0.1:3000`）按路径承接全部请求：

| 路径 | 职责 | 数据 |
|------|------|------|
| `/api/channel`、`/api/models`、`/api/monitor`、`/api/log/*`、`/api/presets` | 模型域管理面（渠道 / combo 公开模型 / 定价 / 探针 / 用量 / 预设） | `server/models.db` |
| `/api/harness/*` | Harness：会话、对话流（NDJSON）、工作区、目录 | `harness/sessions.db` |
| `/v1…`、`/v1beta*`、`/healthz` | 内嵌 gateway：协议桥、选路、转发、计量 | 同进程 `models.db` 目录与用量 |

管理面路由：`GET/POST/PUT/DELETE /api/models`、`/api/models/:key`、`/api/channel`、
`/api/channel/:key`、`POST /api/channel/fetch_models`、`GET /api/monitor`、
`GET/POST /api/monitor/:key`、`GET /api/log/trend`、`/api/log/top`、
`/api/log/channel-stats`、`GET/POST/PUT/DELETE /api/presets`、`/api/presets/:key`。

不再拉起子进程，也没有 `/api/gateway/*` 控制面 HTTP：目录由管理面同进程直接
构建给内嵌 gateway，结算事件直接写回 `usage_logs`。本地认证是单用户桩
（任意 Bearer 视为本地 root，无登录/注册端点）；公开版会替换为真正的认证。

## 模型请求链路

```
harness（g2-harness-runtime） ──ModelFactory（g1-model-request）──▶ gateway.router.dispatch
                                                                     │ 协议桥/选路/重试/计量
                                                                     ▼
                                                         渠道 / combo ──▶ 上游
```

- 渠道、combo（`api_models` 的公开模型行与 routing 分层）只在管理面配置
  （「渠道」「combo」页面）。
- `g2-harness-runtime` 不直接依赖 gateway：每个 turn 通过 `core.harness_types.ModelFactory`
  创建 `ModelSession`；实现由 `apps/mobile/src/http_main.zig` 注入
  （`model_request.inference.factory(gateway)`）。
- Harness 每个 turn 只携带模型名、thinking 与 context window；模型请求在
  `g1-model-request` 内编码为 OpenAI 兼容请求并直接调用同进程 gateway router，
  不经过本机端口。
- 网关对 harness 是 OpenAI 兼容入口；上游可以是不同协议（由网关协议桥转换，
  含跨协议流式转换）。

## 目录结构与分层

`src/` 下每个目录都是根构建里的一个 **module**（没有各自独立的 build.zig /
build.zig.zon）；外部依赖只在根 `build.zig.zon` 声明，各模块实例由根
`build.zig` 统一装配。依赖方向只允许从高 g 层指向低 g 层及同层 g0 基础模块，
**apps 是唯一装配与启动处**：

| 层 | 模块 | 职责 |
|----|------|------|
| g0 | `g0-core/` | 框架 + 共享契约：`core.zig`、`config`、`route`、`dto`、`helper`、`harness_types`（Model/Tool/Record/Context/ModelFactory） |
| g0 | `g0-db/` | 数据库引擎（SQLite 连接/池）、`runtime`、`migration` 执行器、`row_values` |
| g0 | `g0-http/` | HTTP serve / pipeline / router（vendored HTTP 协议栈） |
| g0 | `g0-gateway/` | 内嵌 gateway 引擎：协议桥、派发/选路、计量、转发、装配门面、`catalog_wire` |
| g1 | `g1-harness-context/` | 上下文压缩五阶段（S1–S5） |
| g1 | `g1-harness-storage/` | 会话存储（SQLite + zstd 归档） |
| g1 | `g1-harness-tools/` | 内置工具 + PlatformProfile + ToolsetBuilder/UsagePreset + grep 集成 |
| g1 | `g1-model-request/` | 模型请求实现：请求编码、SSE 解析、调用同进程 gateway |
| g2 | `g2-model/` | 模型管理面：渠道、消耗、价格、探针、用量、目录投影（不调用模型请求） |
| g2 | `g2-presets/` | 通用配置预设 |
| g2 | `g2-harness-runtime/` | Agent 状态机、Scheduler、Host Runtime、workspace |
| g3 | `g3-router/` | 业务路由设置与 HTTP/NDJSON 适配（Harness API） |
| g3 | `g3-config/` | 配置聚合（进程、认证、Harness、gateway 参数） |
| g3 | `g3-migration/` | 迁移编排入口（应用 g2-model + g2-presets 账本） |
| apps | `apps/mobile/` | 唯一启动/装配处：监听、路由挂载、gateway runtime 装配、ModelFactory 注入；前端在 `web/` |

依赖规则：

- `g0-core` / `g0-db` / `g0-http` / `g0-gateway` 是最底层框架与共享契约；`g0-*` 彼此不
  反向依赖业务包。`g0-gateway` 的 `gateway_core` 只含纯数据词汇，不依赖数据库/路由。
- `g1-*` 只依赖 `g0-*`。
- `g2-*` 可依赖 `g1-*` / `g0-*`，不依赖 `g3-*` 或 apps。
- `g3-*` 可依赖 `g2-*` / `g1-*` / `g0-*`，不依赖 apps。
- `apps/mobile` 依赖其余模块并负责全部装配；模块间只通过根 `build.zig` 的
  `imports` 注入依赖，不写相对跨包路径。

其余目录：

```
ui/               前端共享层（kit / theme / shell / router / pages / api / i18n…）
tests/            根级集成测试、wire fixtures、测试辅助
scripts/          本地种子脚本（seed_dev.sh）
config/           .node-version
.github/workflows CI（zig test + fmt + 前端 check/vitest）
zig-pkg/          本机离线依赖缓存（不提交）
```

## 构建

需要：

- **Zig 0.17.1**（见 `build.zig.zon` 的 `minimum_zig_version`）
- **Rust**（桌面 Linux/macOS 上构建 grep 工具曾使用的 `grep` 集成静态库）
- **Node 24**（见 `config/.node-version`）与 **pnpm 11**（前端）

```sh
zig build -Dengine=sqlite -Dapp=mobile            # 产物在 zig-out/bin/kymido-mobile
zig build -Dengine=sqlite -Dapp=mobile -Doptimize=ReleaseFast
```

移动端产品也由同一个根构建产出（没有单独的 apps/mobile/build.zig）：

```sh
zig build -Dengine=sqlite -Dapp=mobile --prefix .kymido/dev/run-7448/zig-out
```

存储端只有 SQLite（嵌入式）。外部依赖（httpx 等）由 `build.zig.zon` 声明；可用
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
| `KYMIDO_WEB_ROOT` | 静态前端根（管理面非 `/api` GET 时回退读取） | `apps/mobile/web/dist` |
| `KYMIDO_LOG_LEVEL` | 日志级别 | `info` |
| `KYMIDO_HARNESS_ENABLED` | 是否启用 Harness（状态展示） | `false` |
| `KYMIDO_HARNESS_OWNER_KEY` | 限定 Harness 路由的 owner；空则要求管理员角色 | — |
| `KYMIDO_HARNESS_CWD` | Harness 默认工作目录 | 进程当前目录 |
| `KYMIDO_HARNESS_PRESET` | 工具预设（`coding` 等） | 按主机自动选择 |
| `KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS` | 并发 turn 上限 | `128` |
| `GATEWAY_RELOAD_SECS` | 内嵌网关目录重载间隔（秒） | `2` |

其余 `GATEWAY_*` 变量见 `src/g3-config/gateway.zig`（最大请求体、选择器、粘性路由、
缓存 TTL、限流、重试、首字节超时、代理等）。

## 测试

```sh
just test                    # zig build test（全部模块 + 集成测试）
just test-module harness     # 单个模块（api/db/core/harness/contract）
just test-filter "usage"     # 按名称过滤
zig build test-live          # 需 KYMIDO_LIVE=1 的真实端点测试（不并入 test）
zig fmt --check src apps tests build.zig
```

前端：

```sh
cd apps/mobile/web
pnpm install
pnpm run check               # svelte-check（tsconfig.app.json）+ tsc（tsconfig.node.json）
pnpm exec vitest run
```

CI（`.github/workflows/ci.yml`）在 ubuntu 上跑三组任务：`zig build test` +
`zig build mobile`、`zig fmt --check`、前端 `pnpm run check` + `vitest run`。

## 开发说明

- 前端在 `apps/mobile/web`（Vite + Svelte；共享源码在 `ui/`）。本地 dev 的
  `ui/shell/dev_session.ts` 会写入占位 Bearer `local-dev`。
- 测试代码放在所在文件底部；跨模块/集成测试放根目录 `tests/`。
- 本地认证目前是单用户桩（无登录页）；公开版会替换为真正的认证。

## License

TODO（尚未选定）。
