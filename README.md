# kymido
kymido 是一个手机上的 harness 项目。你在手机上打开网页，就能和 AI 一起写代码。
它把对话、模型渠道和协议转发装在同一个进程里，后端用 Python 写在 `src/`，启动入口是
`apps/mobile/main.py`，前端在 `apps/mobile/web`，共享源码在 `ui/`。

## 目录结构与分层
`src/` 下每个顶层目录是一个 Python 模块，各自只有一个 `__init__.py` 且只做 re-export；
模块内部子目录禁止 `__init__.py`（namespace package）。依赖方向只允许从高 g 层指向低 g 层
及同层 g0 基础模块，**mobile 是唯一装配与启动处**：

| 层 | 模块 | 职责 |
|----|------|------|
| g0 | `src/g0_core/` | 基础设施与共享契约：`core.py`（错误码）、`config.py`、`db.py`、`dto.py`、`catalog_types.py`、`json_values.py`、`timestamps.py`、`secrets.py`、`row_values.py`、`text.py`、`migration.py`、`harness_types/`（Model/Tool/Record/Context/ModelFactory）与 `http/`（路由、鉴权中间件、错误信封、应用装配） |
| g1 | `src/g1_prompt/` | 系统提示契约（默认文本、动态渲染）与面向模型的英文提示：`registry.py` 注册表 + `prompts/`（system / reminders / tools / manuals / compaction 五组 .md，i18n 模式，key=文件路径）+ `PromptCatalog` 的实现（g0 契约，由消费方注入） |
| g1 | `src/g1_harness_context/` | 上下文压缩五阶段（S0–S5） |
| g1 | `src/g1_harness_storage/` | 会话存储（SQLite，schema v12，含 checkpoint / 分支 / 分叉 / 归档 / 声明分段 / 内部转录 / 结构化上下文 section） |
| g1 | `src/g1_harness_tools/` | 内置工具：`read` / `write` / `grep` / `shell`、`goal` / `context` / `session_history` / `help`（描述由 `PromptCatalog` 构造注入，工具内不持有文本）；`PlatformProfile` / `UsagePreset` / 工具集构建 |
| g1 | `src/g1_model_request/` | 模型请求：请求编码、SSE 解析、协议 codec、选路 `routing.py`、协议转发 `forward.py`、上游端点 `upstream.py` |
| g2 | `src/g2_harness_runtime/` | Agent 状态机、完成协议、工具调度与拦截 pipeline、checkpointing、Scheduler、Host Runtime、workspace |
| g2 | `src/g2_model/` | 模型管理面：渠道、公开模型、routing 校验、目录投影、探活、用量、monitor |
| g2 | `src/g2_presets/` | 通用配置预设 |
| g3 | `src/g3_config/` | 进程配置（环境变量 → Config） |
| g3 | `src/g3_migration/` | 迁移编排入口（应用 g2_model 与 g2_presets 账本） |
| g3 | `src/g3_router/` | HTTP 适配：`admin_routes.py`（/api/*）、`harness_routes.py`（/api/harness/*）、`data_routes.py`（/v1* 数据面）、`views.py`、`event.py`、`stream.py`、`errors.py`、`runtime.py`、`authz.py` |
| app | `apps/mobile/main.py` | 唯一启动/装配处（`mobile` 模块）：`python -m mobile.main`（配置、迁移、路由挂载、Forwarder 与 ModelFactory 注入） |

依赖规则：

- `g0_core` 是最底层框架与共享契约，不反向依赖业务包。记录流的只读投影（`View` / `Reducer`）也在 `g0_core.harness_types.state`——它是 g1/g2 的共享词汇表，不单开模块。
- `g1_*` 只依赖 `g0_*`。文本与状态这类共享物都以 g0 契约表达（`PromptCatalog`、`state`），由消费方组装时注入。**已知例外**：`g1_model_request.history_messages` 直接 import `g1_harness_context` 的 4 个压缩辅助函数（`view_plan` 等）——待改成 `Request` 带组装好的视图函数（g2 注入），单独处理。
- `g2_*` 可依赖 `g1_*` / `g0_*`，不依赖 `g3_*` 或 `mobile`。
- `g3_*` 可依赖 `g2_*` / `g1_*` / `g0_*`，不依赖 `mobile`。
- `mobile` 依赖其余模块并负责全部装配。

其余目录：

```
ui/                        前端共享层（kit / theme / shell / router / pages / api / i18n…）
apps/mobile/web/         前端应用（Vite + Svelte，构建输出 apps/mobile/web/dist）
tests/                   全部测试：Python（pytest，按顶层模块分子目录：tests/<模块名>/test_<模块>.py）与前端测试辅助文件
src/.deps/               Python 依赖（pip --target 安装，不入库）
scripts/seed_dev.sh      本地演示数据注入
pyproject.toml / ty.toml  pytest 与 ty 的配置（根目录）
justfile                   日常命令（run / dev / test / py-test / py-check / py-deps / web-check / web-test / web-build）
.github/workflows/ci.yml CI（python job：pytest + ty check；frontend job）
```

## 依赖与构建
需要 Python 3.14，依赖装在 `src/.deps`：

```sh
just py-deps      # python3 -m pip install --only-binary=:all: --target src/.deps aiohttp pytest ty
```

前端需要 Node 24 与 pnpm 11（`apps/mobile/web` 与 `ui` 各自需要 `pnpm install`；
`apps/mobile/web` 通过 Vite alias 引用 `ui/` 源码）。

## 运行
```sh
just run            # Python 后端：PYTHONPATH=apps:src:src/.deps python3 -m mobile.main
just dev            # ./apps/mobile/mobile.sh：Python 后端 + 演示数据 + Vite 前端 dev 服务器
# 或手动：
export KYMIDO_JWT_SECRET=dev-secret
export KYMIDO_DATA_DIR=$HOME/.kymido
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps:src:src/.deps python3 -m mobile.main
```

常用环境变量：

| 变量 | 作用 | 默认 |
|------|------|------|
| `KYMIDO_LISTEN` | 单进程监听地址（管理面 + Harness + 数据面） | `127.0.0.1:3000` |
| `KYMIDO_DATA_DIR` | 统一数据根目录：管理面 `server/models.db`，Harness `harness/sessions.db` | `.kymido` |
| `KYMIDO_JWT_SECRET` | JWT 密钥（启动时必须非空） | — |
| `KYMIDO_WEB_ROOT` | 静态前端根（非 `/api`、非 `/v1` 的 GET 回退 index.html） | `apps/mobile/web/dist` |
| `KYMIDO_LOG_LEVEL` | 日志级别 | `info` |
| `KYMIDO_HARNESS_ENABLED` | 是否启用 Harness（状态展示） | `false` |
| `KYMIDO_HARNESS_OWNER_KEY` | 限定 Harness 路由的 owner；空则要求管理员角色 | — |
| `KYMIDO_HARNESS_CWD` | Harness 默认工作目录 | 进程当前目录 |
| `KYMIDO_HARNESS_PRESET` | 工具预设（`coding` 等） | 按主机自动选择 |
| `KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS` | 并发 turn 上限 | `128` |

## 测试
```sh
just py-test                 # PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/
just py-check                 # src/.deps/bin/ty check --extra-search-path src/.deps
```

前端：

```sh
pnpm -C apps/mobile/web check
pnpm -C apps/mobile/web build
pnpm -C apps/mobile/web test
```

CI（`.github/workflows/ci.yml`）包含 `python` job（Python 3.14：pytest + ty check）与 `frontend` job
（check + vitest）。

## 开发说明
- 禁止生成 `.pyc` / `__pycache__`：运行任何 Python 都要带 `PYTHONDONTWRITEBYTECODE=1`。
- 注释用中文、标识符用英文；注释只写实现与维护者需要的信息。
- `__init__.py` 只做 re-export；自有代码不使用 `__all__`。
- `match` 只用于 3 个及以上分支，1–2 个分支用 `if`（由
  `tests/g0_core/test_g0_core_layout.py` 守护）。
- 测试放在 `tests/<顶层模块名>/test_<模块>.py`，每个测试函数必须有 docstring；
  公共类/函数/方法必须有 docstring。
- 前端在 `apps/mobile/web`（Vite + Svelte；共享源码在 `ui/`）。本地 dev 的
  `ui/shell/dev_session.ts` 会写入占位 Bearer `local-dev`。
- 本地认证目前是单用户桩（无登录页）；公开版会替换为真正的认证。

## License
本项目使用 **PolyForm Noncommercial License 1.0.0**，见根目录 `LICENSE`。允许非商业使用，商业使用需另行授权。
