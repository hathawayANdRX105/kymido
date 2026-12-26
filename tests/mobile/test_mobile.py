"""mobile：单进程装配入口的端到端冒烟（路由、鉴权、静态与数据目录）。"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

from aiohttp import web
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


def test_build_app_wires_data_routes(tmp_path: Path) -> None:
    """build_app 挂载 /v1 数据面路由：未知模型返回 404 no_candidate（PUBLIC，无需 Bearer）。"""
    env = {"KYMIDO_DATA_DIR": str(tmp_path / "data"), "KYMIDO_JWT_SECRET": "x", "KYMIDO_HARNESS_CWD": str(tmp_path)}
    app = build_app(env)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                r = await client.post("/v1/chat/completions", json={"model": "alias", "messages": []})
                assert r.status == 404
                assert (await r.json())["error"]["code"] == "no_candidate"
                r = await client.post("/v1beta/models/alias:generateContent", json={"contents": []})
                assert r.status == 404
                assert (await r.json())["error"]["code"] == "no_candidate"
                r = await client.get("/api/harness/status")
                assert r.status == 401

        run_async(scenario())
    finally:
        run_async(app.cleanup())


class _ChatUpstream:
    """假上游：/v1/chat/completions 返回带完成调用（goal action=done）的 SSE。"""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    def make_app(self) -> web.Application:
        app = web.Application()
        app.router.add_post("/v1/chat/completions", self._chat)
        return app

    async def _chat(self, request: web.Request) -> web.StreamResponse:
        body = await request.read()
        self.requests.append(
            {"headers": {name.lower(): value for name, value in request.headers.items()}, "body": body}
        )
        response = web.StreamResponse(status=200, headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)
        frames = (
            'data: {"choices":[{"delta":{"content":"done"}}]}\n\n'
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","type":"function","function":{"name":"goal","arguments":"{\\"action\\":\\"done\\"}"}}]}}]}\n\n'
            'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":11,"completion_tokens":7,"total_tokens":18}}\n\n'
            "data: [DONE]\n\n"
        )
        await response.write(frames.encode())
        await response.write_eof()
        return response


def test_harness_prompt_uses_forwarder_model_factory(tmp_path: Path) -> None:
    """建渠道+模型别名后，/api/harness/prompt 通过 Forwarder 打到假上游并完成一个 turn。"""

    async def scenario() -> None:
        upstream = _ChatUpstream()
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            base_url = str(upstream_server.make_url("/")).rstrip("/")
            data_dir = tmp_path / "data"
            env = {
                "KYMIDO_DATA_DIR": str(data_dir),
                "KYMIDO_JWT_SECRET": "x",
                "KYMIDO_HARNESS_CWD": str(data_dir),
            }
            app = build_app(env)
            try:
                async with TestClient(TestServer(app)) as client:
                    h = {"Authorization": "Bearer dev"}
                    r = await client.post(
                        "/api/channel",
                        json={
                            "name": "c",
                            "channel_type": "openai",
                            "base_url": base_url,
                            "keys": ["sk-1"],
                            "models": ["alias"],
                        },
                        headers=h,
                    )
                    assert r.status == 201
                    r = await client.post("/api/harness/session", json={"title": "t"}, headers=h)
                    assert r.status == 200
                    session_id = (await r.json())["session_id"]
                    r = await client.post(
                        "/api/harness/prompt",
                        json={"session_id": session_id, "text": "hi", "model": "alias"},
                        headers=h,
                    )
                    assert r.status == 200
                    lines = [json.loads(line) for line in (await r.text()).splitlines() if line.strip()]
                    assert all(line["type"] != "error" for line in lines)
                    assert any(line["type"] == "final" and line["text"] == "done" for line in lines)
                    done = [line for line in lines if line["type"] == "done"]
                    assert done and done[-1]["stop_reason"] == "end_turn"
                    assert len(upstream.requests) == 1
                    assert upstream.requests[0]["headers"]["authorization"] == "Bearer sk-1"
                    sent = json.loads(upstream.requests[0]["body"])
                    assert sent["model"] == "alias" and sent["stream"] is True
                    assert sent["stream_options"] == {"include_usage": True}
                    # 每次上游尝试都写入 usage_logs（请求日志），供前端用量页聚合。
                    db = sqlite3.connect(str(data_dir / "server" / "models.db"))
                    try:
                        rows = db.execute(
                            "SELECT model, channel_key, prompt, completion, total_tokens, status_code, is_stream FROM usage_logs"
                        ).fetchall()
                    finally:
                        db.close()
                    assert rows == [("alias", "1", 11, 7, 18, 200, 1)]
            finally:
                await app.cleanup()
        finally:
            await upstream_server.close()

    run_async(scenario())
