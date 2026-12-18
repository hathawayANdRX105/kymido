# kymido harness 拆分草稿（未提交）

以 harness 为中心的公开项目草稿，等你查看后再决定怎么提交。
根目录的 `README.md` 仍是 monorepo 的原文，未改。

## 命名计划（尚未执行）

- 新项目（本目录）沿用 **kymido** 这个名字，面向公开
- 原 monorepo 改名 **mi-mono**（GitHub 仓库名、本地目录、文档都需要改，等你确认）

## 目录结构

```
kymido-harness/
├── src/                Harness 本体（main/root/acp/host/model…，runtime/ storage/ tool/
│                       context/ config/ http/ assembly/ migrations/）
├── g0-core/            基础层（config / db / http 管线 / route / dto / helper / mi-http 镜像）
├── g1-bootstrap/       进程启动配置
├── g1-gateway/         网关引擎（纯引擎，只依赖 g0 的 http_serve）
├── g2-reply/           模型请求管理面：渠道、别名、探针、目录导出、控制面
├── g2-presets/         模型预设
├── g2-harness/         Harness 包（build.zig、tests、benchmark、integration/grep）
├── apps/
│   └── mobile/         移动端产品：一个可执行文件多种角色（multicall）
│       ├── src/main.zig        角色分派 + 启动器（看护三个子进程）
│       ├── src/http_main.zig   管理面（reply + presets）
│       ├── src/harness_main.zig Harness HTTP（/api/harness/*）
│       ├── src/gateway_main.zig 网关进程（g1-gateway host）
│       ├── src/schema.zig      kymido.db 的 schema 选择
│       ├── web/               前端控制台（vite）
│       └── mobile.sh          开发启动脚本
├── ui/                 前端共享层
├── tests/              根测试与 wire fixtures
├── scripts/, config/, justfile, build.zig, build.zig.zon
└── zig-pkg/            本机离线依赖（不提交）
```

## 三个独立进程（apps/mobile 的启动器管理）

| 进程 | 入口 | 职责 | 默认端口 |
|------|------|------|----------|
| `kymido-mobile http` | `apps/mobile/src/http_main.zig` | reply（渠道/别名/探针/目录/控制面）+ presets，持有 `kymido.db` | `KYMIDO_LISTEN` = 127.0.0.1:3000 |
| `kymido-mobile harness` | `apps/mobile/src/harness_main.zig` | `/api/harness/*`（会话、SSE 对话、工作区、模型选择），持有 `sessions.db` | `KYMIDO_HARNESS_LISTEN` = 127.0.0.1:3001 |
| `kymido-mobile gateway` | `apps/mobile/src/gateway_main.zig` | `/v1…` 模型请求数据面（协议桥、选路、转发、计量） | `GATEWAY_LISTEN` = 127.0.0.1:3002 |

- `kymido-mobile serve`（启动器，`apps/mobile/src/main.zig`）负责启动三者、看护与重启。
- 单个可执行文件按 argv 分派角色（multicall）：启动器用 `std.process.spawn` 起
  `kymido-mobile http|harness|gateway` 子进程（`std.process.spawn` 就是 Zig 里
  “启动进程”的函数；线程则用 `std.Thread.spawn`）。
- **失联重启是事件驱动的**：每个孩子一个 `pidfd`（`pidfd_open`），用 `poll` 等
  “孩子退出”事件，不轮询；谁退了就 `wait` + 重新 spawn（200ms 退避，日志
  `[bootstrap] <name> exited (...); restarting (#n)`）。
- SIGINT/SIGTERM/SIGHUP 通过信号处理器写自管道唤醒同一个 `poll`，随后收掉全部
  孩子并退出。
- 控制面令牌：bootstrap 生成（或读 `GATEWAY_CONTROL_TOKEN`）随机令牌，传给
  http 与 gateway；gateway 通过 `GET /api/gateway/catalog` 拉目录并周期重载
  （`GATEWAY_RELOAD_SECS` 默认 2）。

## 网关形态

- `g1-gateway` 是纯引擎；`g2-reply` 内嵌装配它（同进程、独立监听口）。
- 数据面使用 `open` 形态 + `LocalAuthGate`（`g1-gateway/src/host/local_gate.zig`）：
  harness-only 没有 user/token 表，网关填入一个合成的本地 token（`default` 分组），
  只做模型解析与路由。真正的鉴权由宿主的本地认证桩负责。
- `/api/gateway/catalog` 只导出渠道、路由单元（别名路由）与模型价格；
  `/api/gateway/usage` 校验控制令牌后返回 204（暂不落库）。

## Harness 的模型配置（使用 reply + gateway）

- 渠道与别名配置只在 reply（渠道页 `/api/channel`、别名页 `/api/models`）。
- harness 侧不再手工配 base_url/key：`apps/harness` 每 5 秒读取一次网关目录
  （`GET /api/gateway/catalog`），把可路由的 `publicModel` 同步成
  `gateway` profile 的模型列表：
  - profile：`key = gateway`，名称“本地网关”，`base_url = http://<gateway>/v1`，
    `api_key` 为占位（网关 open 形态不校验）
  - 每个 publicModel 一条 `harness_models` 记录（alias = 模型名，efforts
    low/medium/high），没有有效选中项时自动选第一个
- 请求链：`harness model.zig` → 本地 `/v1/chat/completions` → 网关（协议转换/
  选路/重试）→ 渠道 → 上游。
- 已实测：harness 会话提示 “ping” → 网关 → mock 上游 → 返回 “pong”。

## 本机（Android 沙箱）运行

普通电脑（Zig 0.17.1、pnpm、Node 24）：`just dev`（即 `apps/mobile/mobile.sh`）。

本机额外适配（不在仓库里）：
`PATH=~/tools/bin:~/tools/zig/.../bin`、`LIBRARY_PATH`/`LD_LIBRARY_PATH=/data/user/0/io.piphone/files/usr/lib`、
zig 二进制的 CPU 型号表打过 SVE 补丁、`~/tools/bin/cc` 模拟 cc、`zig-pkg/` 有全部依赖。

构建：`zig build -Dengine=sqlite -Dapp=mobile --prefix ~/tools/kymido-harness-out`
产物：单个 `kymido-mobile`（`serve` 启动器 + `http` / `harness` / `gateway` 三个角色）。

## 已知问题 / 待办

- [x] 用量统计：`usage_logs`（reply 迁移 0006）+ `/api/log/{trend,top,channel-stats}`，网关结算事件落库
- [ ] `ui/api` 里残留 forum/billing/user 客户端文件（注册表已精简，文件本身还在）
- [ ] home 页文案与残留 i18n key
- [ ] 本地认证桩的正式替换（没有 token 时 API 返回 401；前端 dev 已用占位 Bearer）
- [ ] README 重写、`AGENTS.md`/`aoci*`/CI 工作流旧路径检查
- [ ] 公开仓库名与 License
- [ ] 原 monorepo 改名 mi-mono
