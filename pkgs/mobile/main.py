"""mobile —— 单进程产品装配与启动入口。

这是唯一把各层接起来的地方：配置 → models.db/sessions.db → 迁移 → 模型/预设/
Harness 路由与鉴权 → aiohttp 应用；`python -m mobile.main` 启动服务。
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Any

from aiohttp import web

from g0_core.db import Database
from g0_core.http.application import create_app
from g0_core.http.auth import AuthPolicy
from g0_core.http.routes import Access, RouteSpec
from g1_harness_tools import PlatformProfile, UsagePreset
from g1_harness_tools.builder import build as build_toolset
from g2_harness_runtime.runtime import RuntimeConfig as HarnessRuntimeConfig
from g3_config import Config, load as load_config
from g3_migration import apply as apply_migrations
from g3_router import ADMIN_ROUTES, HARNESS_ROUTES, RouterRuntime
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


def _build_harness_runtime(cfg: Config) -> RouterRuntime:
    data_dir = cfg.value("config.paths.data_dir") or ".kymido"
    harness_dir = os.path.join(data_dir, "harness")
    os.makedirs(harness_dir, exist_ok=True)
    configured_cwd = cfg.value("config.harness.cwd") or ""
    cwd = configured_cwd or os.getcwd()
    profile = PlatformProfile.detect()
    preset = UsagePreset.parse(cfg.value("config.harness.preset") or "") or UsagePreset.initial(
        profile.os, profile.pwsh is not None
    )
    toolset = build_toolset(profile, preset)
    runtime_config = HarnessRuntimeConfig(
        database_path=os.path.join(harness_dir, "sessions.db"),
        cwd=cwd,
        home_dir=os.path.expanduser("~"),
        tools=toolset.tools,
        model_factory=None,
        max_concurrent_turns=_parse_max_turns(cfg),
    )
    return RouterRuntime(runtime_config, owner_key=cfg.value("config.harness.owner_key") or "")


def build_app(config: dict[str, str] | None = None) -> web.Application:
    """装配 aiohttp 应用：路由表、鉴权、models.db 与 Harness 运行时。"""
    cfg = load_config(env=config if config is not None else dict(os.environ))
    models_db = _open_models_db(cfg)
    harness = _build_harness_runtime(cfg)
    routes = (RouteSpec("GET", "/healthz", healthz, Access.PUBLIC), *ADMIN_ROUTES, *HARNESS_ROUTES)
    app = create_app(
        routes,
        auth_policy=LocalAuth(),
        jwt_secret=cfg.value("config.auth.jwt_secret") or "",
        web_root=cfg.value("config.server.web_root") or "",
    )
    app[MODELS_DB_KEY] = models_db
    app[HARNESS_RUNTIME_KEY] = harness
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
