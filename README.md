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
harness（g2-harness-model） ──同进程 gateway.router.dispatch──▶ 内嵌 gateway 引擎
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
src/
  g0-core/           基础层：config / db / http 管线 / route / dto / helper / mi-http 镜像
  g1-bootstrap/      进程启动配置
  g1-gateway/        网关引擎（纯引擎，已内嵌进单进程）
  g2-model-reply/    模型域管理面：渠道、combo、价格、探针、用量、目录
  g2-presets/        模型预设
  g2-harness-types/  Harness 共享契约（Model / Tool / Record / ContextOptions）
  g2-harness-context/      上下文压缩阶梯
  g2-harness-storage/      会话存储（SQLite + zstd 归档）
  g2-harness-runtime/      Agent 状态机与 Scheduler
  g2-harness-tools/        内置工具 + PlatformProfile + grep 集成
  g2-harness-assembly/     ToolsetBuilder 按用途/平台装配工具
  g2-harness-config/       Harness ZON/环境/CLI 配置
  g2-harness-model/        模型请求层（OpenAI 兼容 SSE、直连内嵌 gateway）
  g2-harness-http/         Harness HTTP 适配层（/api/harness/*）
  g2-harness/              Harness 入口/宿主（host、workspace、acp、main）
apps/mobile/         移动端产品：单进程入口 + 前端控制台（web/）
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
