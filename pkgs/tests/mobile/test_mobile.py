"""mobile：单进程装配入口的端到端冒烟（路由、鉴权、静态与数据目录）。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from aiohttp.test_utils import TestClient, TestServer

from mobile.main import LocalAuth, build_app


def run_async(coro: Any) -> Any:
    """在测试里同步执行一个协程。"""
    return asyncio.run(coro)


def test_local_auth_is_root() -> None:
    """本地认证桩：任意 token 视为本地 root（role 100）。"""
    auth = LocalAuth()
    claims = auth.verify_access("anything", "secret")
    assert auth.claim_sub(claims) == "local" and auth.claim_role(claims) == 100


def test_build_app_wires_models_and_harness(tmp_path: Path) -> None:
    """build_app 建库、迁移并挂载模型/预设/Harness 路由；鉴权与错误信封生效。"""
    env = {"KYMIDO_DATA_DIR": str(tmp_path), "KYMIDO_JWT_SECRET": "x", "KYMIDO_HARNESS_CWD": str(tmp_path)}
    app = build_app(env)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/healthz")
                assert r.status == 200 and await r.json() == {"status": "ok"}
                r = await client.get("/api/harness/status", headers=h)
                assert r.status == 200 and (await r.json())["enabled"]

                r = await client.post("/api/harness/session", json={"title": "t"}, headers=h)
                assert r.status == 200
                sid = (await r.json())["session_id"]
                r = await client.post("/api/harness/session/history", json={"session_id": sid}, headers=h)
                assert r.status == 200 and (await r.json())["messages"] == []

                r = await client.post("/api/channel", json={"name": "c", "base_url": "https://api.example.com"}, headers=h)
                assert r.status == 201
                r = await client.get("/api/channel", headers=h)
                assert (await r.json())["total"] == 1

                r = await client.get("/api/presets", headers=h)
                assert r.status == 200
                r = await client.get("/api/models", headers=h)
                assert r.status == 200 and (await r.json())["total"] == 0

                r = await client.get("/api/harness/status")
                assert r.status == 401 and (await r.json())["code"] == "unauthorized"

                r = await client.post("/api/harness/session", json={"cwd": "relative"}, headers=h)
                assert r.status == 400 and (await r.json())["code"] == "bad_request"

                r = await client.get("/api/does-not-exist", headers=h)
                assert r.status == 404 and (await r.json())["code"] == "not_found"

        run_async(scenario())
    finally:
        run_async(app.cleanup())


def test_static_spa_fallback_keeps_api_404(tmp_path: Path) -> None:
    """静态前端开启时：未知前端路径回退 index.html，/api 与 /v1 未知路径仍 404。"""
    web_root = tmp_path / "web"
    web_root.mkdir()
    (web_root / "index.html").write_text("<html>spa</html>", encoding="utf-8")
    data_dir = tmp_path / "data"
    env = {
        "KYMIDO_DATA_DIR": str(data_dir),
        "KYMIDO_JWT_SECRET": "x",
        "KYMIDO_HARNESS_CWD": str(data_dir),
        "KYMIDO_WEB_ROOT": str(web_root),
    }
    app = build_app(env)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/")
                assert r.status == 200 and "spa" in await r.text()
                r = await client.get("/some/spa/path")
                assert r.status == 200 and "spa" in await r.text()
                r = await client.get("/api/does-not-exist", headers=h)
                assert r.status == 404 and (await r.json())["code"] == "not_found"
                r = await client.get("/v1/does-not-exist", headers=h)
                assert r.status == 404
                r = await client.get("/api/harness/status", headers=h)
                assert r.status == 200 and (await r.json())["enabled"]

        run_async(scenario())
    finally:
        run_async(app.cleanup())


def test_build_app_rejects_missing_jwt_secret_on_run(monkeypatch) -> None:
    """未设置 KYMINO_JWT_SECRET 时启动被拒（JwtSecretRequired）。"""
    from mobile import main as app_main

    monkeypatch.setenv("KYMIDO_JWT_SECRET", "")
    try:
        app_main.run()
        raised = False
    except SystemExit as exc:
        raised = "JwtSecretRequired" in str(exc)
    assert raised
