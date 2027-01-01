"""mobile —— 单进程产品装配与启动入口。

这是唯一把各层接起来的地方：配置 → models.db/sessions.db → 迁移 → 模型/预设/
Harness/数据面路由与鉴权 → aiohttp 应用；`python -m mobile.main` 启动服务。

运行形态：
- 单进程、单一 HTTP 监听（`KYMIDO_LISTEN`，默认 `127.0.0.1:3000`）按路径承接全部请求。
- 路由分组（全部由本模块装配）：
  - `/api/channel`、`/api/models`、`/api/monitor`、`/api/log/*`、`/api/presets`：模型域管理面
    （渠道 / 公开模型别名 / 定价 / 探活 / 用量 / 预设），数据在 `{KYMIDO_DATA_DIR}/server/models.db`；
    访问级别 ADMIN（需要 `role >= 10`）。
  - `/api/harness/*`：Harness（会话、对话流 NDJSON、工作区、目录、checkout / rewind / fork /
    checkpoint），数据在 `{KYMIDO_DATA_DIR}/harness/sessions.db`（schema v10）；访问级别 USER（需要 Bearer）。
  - `/v1/chat/completions`、`/v1/responses`、`/v1/messages`、`/v1beta/models/{model}:generateContent`、
    `/v1beta/models/{model}:streamGenerateContent`、`/v1/{tail}`：数据面协议转发，访问级别 PUBLIC
    （不做鉴权闸）。
  - `/healthz`：存活探针，PUBLIC。
- 静态前端：`KYMIDO_WEB_ROOT`（默认 `apps/mobile/web/dist`）存在时，非 `/api`、非 `/v1` 的 GET
  回退到 `index.html`。
- 本地认证是单用户桩：任意 `Authorization: Bearer <token>` 视为本地 root（role 100），没有登录/注册端点。
- 模型请求链路：
  - 管理面配置渠道与公开模型别名（`api_models`，含 `routing` 分层）；
  - 进程内创建一个共享的 `Forwarder`（`g1_model_request.forward`），其目录提供者为
    `lambda: g2_model.catalog.load_catalog(models_db)`（每次请求重新读取，不缓存）；
  - Harness 的 `ModelFactory` 为 `g1_model_request.factory(ForwarderBackend(forwarder))`：
    `OpenAiModel` 把请求编码成 OpenAI chat 请求（`stream: true`），`ForwarderBackend.complete` 在同步
    上下文调用 `Forwarder.forward(method="POST", protocol=CHAT, ...)`，把上游 SSE / JSON 读回成
    `BackendResponse`；`RequestConfig.model` 指定公开模型别名（`Runtime.model_name` 为空，请求必须带 model）；
  - 数据面路由与 Harness 共用同一个 `Forwarder`（共享 `HealthTable` 与 `RoundRobinTable`）；
  - `Forwarder` 选路（`g1_model_request.routing.select_route`）后按上游协议转发：同协议透传（仅改写 model
    字段）、跨协议 `src.decode_request → IR → dst.encode_request`（响应同理，流式逐行）；
  - 每次上游尝试都通过 `on_usage` 记录一条请求日志（`UsageRecord` → `g2_model.usage_service.record_usage_event`
    写入 `models.db` 的 `usage_logs`），供前端用量页面（`/api/log/trend`、`/api/log/top`、
    `/api/log/channel-stats`）聚合使用；不做配额/消费逻辑，只保留请求与 token 数据；
  - 不做鉴权闸、配额、计量计费、缓存、粘性、限流与代理池。
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aiohttp import web

from g0_core.db import Database
from g0_core.http.application import create_app
from g0_core.http.auth import AuthPolicy
from g0_core.http.routes import Access, RouteSpec
from g1_harness_tools import PlatformProfile, UsagePreset
from g1_harness_tools.assembly.builder import build as build_toolset
from g1_model_request import Forwarder, ForwarderBackend, UsageRecord, factory as model_factory
from g1_prompt import registry as prompt_registry
from g2_harness_runtime.runtime import RuntimeConfig as HarnessRuntimeConfig
from g2_model import UsageEvent, load_catalog, record_usage_event
from g3_config import Config, load as load_config
from g3_migration import apply as apply_migrations
from g3_router import ADMIN_ROUTES, DATA_ROUTES, FORWARDER_KEY, HARNESS_ROUTES, RouterRuntime
from g3_router.admin_routes import MODELS_DB_KEY
from g3_router.harness_routes import HARNESS_RUNTIME_KEY

CONFIG_KEY: web.AppKey[Config] = web.AppKey("kymido.config", Config)


async def healthz(_: web.Request) -> web.StreamResponse:
    """GET /healthz：存活探针。"""
    return web.json_response({"status": "ok"})


@dataclass(frozen=True, slots=True)
class LocalClaims:
    """本地单用户桩的 claims：固定为 root 角色。"""

    sub: str = "local"
    role: int = 100


class LocalAuth(AuthPolicy):
    """本地单用户认证桩：任意 Bearer 视为本地 root。"""

    def verify_access(self, token: str, jwt_secret: str) -> LocalClaims:
        """任意 token 都映射成固定 root claims。"""
        return LocalClaims()

    def claim_sub(self, claims: Any) -> str:
        """取 claims 的 subject（本地固定 "local"）。"""
        sub: str = claims.sub
        return sub

    def claim_role(self, claims: Any) -> int:
        """取 claims 的角色（本地固定 100）。"""
        role: int = claims.role
        return role


def _parse_max_turns(cfg: Config) -> int:
    try:
        return int(cfg.value("config.harness.max_concurrent_sessions") or "128")
    except ValueError:
        return 128


def _open_models_db(cfg: Config) -> Database:
    data_dir = cfg.value("config.paths.data_dir") or ".kymido"
    server_dir = os.path.join(data_dir, "server")
    os.makedirs(server_dir, exist_ok=True)
    db = Database.open(os.path.join(server_dir, "models.db"))
    apply_migrations(db)
    return db


def _usage_recorder(models_db: Database) -> Callable[[UsageRecord], None]:
    """把 Forwarder 的用量摘要写成 models.db 的 usage_logs 行（本地单用户固定 user_key=local）。"""

    def record(record: UsageRecord) -> None:
        record_usage_event(
            models_db,
            UsageEvent(
                user_key="local",
                token_key="local",
                channel_key=record.channel_key,
                model=record.model,
                prompt_tokens=record.prompt_tokens,
                completion_tokens=record.completion_tokens,
                cached_tokens=record.cached_tokens,
                duration_ms=record.duration_ms,
                first_token_ms=record.first_token_ms,
                is_stream=record.is_stream,
                status_code=record.status_code,
            ),
        )

    return record


def _build_harness_runtime(cfg: Config, forwarder: Forwarder) -> RouterRuntime:
    data_dir = cfg.value("config.paths.data_dir") or ".kymido"
    harness_dir = os.path.join(data_dir, "harness")
    os.makedirs(harness_dir, exist_ok=True)
    configured_cwd = cfg.value("config.harness.cwd") or ""
    cwd = configured_cwd or os.getcwd()
    profile = PlatformProfile.detect()
    preset = UsagePreset.parse(cfg.value("config.harness.preset") or "") or UsagePreset.initial(
        profile.os, profile.pwsh is not None
    )
    toolset = build_toolset(profile, preset, prompts=prompt_registry)
    runtime_config = HarnessRuntimeConfig(
        database_path=os.path.join(harness_dir, "sessions.db"),
        cwd=cwd,
        home_dir=os.path.expanduser("~"),
        tools=toolset.tools,
        model_factory=model_factory(ForwarderBackend(forwarder)),
        max_concurrent_turns=_parse_max_turns(cfg),
    )
    return RouterRuntime(runtime_config, owner_key=cfg.value("config.harness.owner_key") or "")


def build_app(config: dict[str, str] | None = None) -> web.Application:
    """装配 aiohttp 应用：路由表、鉴权、models.db、转发器与 Harness 运行时。"""
    cfg = load_config(env=config if config is not None else dict(os.environ))
    models_db = _open_models_db(cfg)
    forwarder = Forwarder(lambda: load_catalog(models_db), on_usage=_usage_recorder(models_db))
    harness = _build_harness_runtime(cfg, forwarder)
    routes = (RouteSpec("GET", "/healthz", healthz, Access.PUBLIC), *ADMIN_ROUTES, *HARNESS_ROUTES, *DATA_ROUTES)
    app = create_app(
        routes,
        auth_policy=LocalAuth(),
        jwt_secret=cfg.value("config.auth.jwt_secret") or "",
        web_root=cfg.value("config.server.web_root") or "",
    )
    app[MODELS_DB_KEY] = models_db
    app[HARNESS_RUNTIME_KEY] = harness
    app[FORWARDER_KEY] = forwarder
    app[CONFIG_KEY] = cfg

    async def _close(_: web.Application) -> None:
        harness.close()
        models_db.close()

    app.on_cleanup.append(_close)
    return app


def serve(app: web.Application, listen: str) -> None:
    """在 `host:port` 上监听并阻塞直到退出。"""
    host, _, port_text = listen.rpartition(":")
    web.run_app(app, host=host or "127.0.0.1", port=int(port_text))


def run(env: dict[str, str] | None = None) -> None:
    """读环境配置并启动服务；缺 JWT 密钥时直接退出。"""
    cfg = load_config(env=dict(os.environ) if env is None else env)
    if not cfg.value("config.auth.jwt_secret"):
        raise SystemExit("JwtSecretRequired")
    app = build_app(dict(os.environ) if env is None else env)
    serve(app, cfg.value("config.server.listen") or "127.0.0.1:3000")


def main(argv: list[str] | None = None) -> None:
    """命令行入口：支持 `serve` 子命令，未知参数同样走 serve。"""
    args = sys.argv[1:] if argv is None else argv
    _ = args  # 目前只有 serve 一种行为；保留参数位以便后续加子命令
    run()


if __name__ == "__main__":
    main()
