"""g3_router.admin_routes：模型管理面 HTTP 接口（渠道/模型/探活/用量日志/预设）。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from aiohttp.test_utils import TestClient, TestServer

from g0_core.db import Database
from g0_core.http.application import create_app
from g3_migration import apply as apply_migrations
from g3_router.admin_routes import MODELS_DB_KEY, ROUTES


class _AdminAuth:
    def verify_access(self, token: str, jwt_secret: str) -> Any:
        return type("C", (), {"sub": "admin", "role": 100})()

    def claim_sub(self, claims: Any) -> str:
        sub: str = claims.sub
        return sub

    def claim_role(self, claims: Any) -> int:
        role: int = claims.role
        return role


class _ViewerAuth:
    def verify_access(self, token: str, jwt_secret: str) -> Any:
        return type("C", (), {"sub": "viewer", "role": 1})()

    def claim_sub(self, claims: Any) -> str:
        sub: str = claims.sub
        return sub

    def claim_role(self, claims: Any) -> int:
        role: int = claims.role
        return role


def _app(tmp_path: Path, auth: Any | None = None) -> tuple[Any, Database]:
    db = Database.open(str(tmp_path / "models.db"))
    apply_migrations(db)
    app = create_app(ROUTES, auth_policy=auth or _AdminAuth(), jwt_secret="x")
    app[MODELS_DB_KEY] = db
    return app, db


def run_async(coro: Any) -> Any:
    """在测试里同步执行一个协程。"""
    return asyncio.run(coro)


def test_http_channel_crud(tmp_path: Path) -> None:
    """渠道 HTTP：列表分页、创建 201、详情、更新、删除 204、缺失 404。"""
    app, db = _app(tmp_path)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/api/channel", headers=h)
                assert r.status == 200 and (await r.json()) == {"items": [], "total": 0, "page": 1, "size": 20}

                r = await client.post("/api/channel", json={"name": "c1", "base_url": "https://api.example.com"}, headers=h)
                assert r.status == 201
                created = await r.json()
                key = created["key"]
                assert created["name"] == "c1" and created["key_count"] == 0

                r = await client.get(f"/api/channel/{key}", headers=h)
                assert r.status == 200 and (await r.json())["name"] == "c1"

                r = await client.put(f"/api/channel/{key}", json={"name": "renamed"}, headers=h)
                assert r.status == 200 and (await r.json())["name"] == "renamed"

                r = await client.get("/api/channel", headers=h)
                assert (await r.json())["total"] == 1

                r = await client.post("/api/channel", json={"base_url": "https://x"}, headers=h)
                assert r.status == 400 and (await r.json())["code"] == "name_required"

                r = await client.delete(f"/api/channel/{key}", headers=h)
                assert r.status == 204
                r = await client.get(f"/api/channel/{key}", headers=h)
                assert r.status == 404 and (await r.json())["code"] == "not_found"
                r = await client.delete(f"/api/channel/{key}", headers=h)
                assert r.status == 404

        run_async(scenario())
    finally:
        db.close()


def test_http_model_crud_and_validation(tmp_path: Path) -> None:
    """模型 HTTP：创建、更新、冲突 409、校验 400、删除。"""
    app, db = _app(tmp_path)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.post("/api/models", json={"name": "gpt-public", "upstream": "gpt-real", "api_key": "secret-12345"}, headers=h)
                assert r.status == 201
                created = await r.json()
                key = created["key"]
                assert "api_key" not in created and "secret-12345" not in created["masked_key"]

                r = await client.post("/api/models", json={"name": "gpt-public", "upstream": "u2"}, headers=h)
                assert r.status == 409 and (await r.json())["code"] == "alias_taken"

                r = await client.post("/api/models", json={"name": "bad", "upstream": "u", "llm_icon": "Bad Icon"}, headers=h)
                assert r.status == 400 and (await r.json())["code"] == "bad_llm_icon"

                r = await client.put(f"/api/models/{key}", json={"owner": "team"}, headers=h)
                assert r.status == 200 and (await r.json())["owner"] == "team"

                r = await client.get("/api/models", headers=h)
                body = await r.json()
                assert body["total"] == 1 and body["items"][0]["alias"] == "gpt-public"

                r = await client.delete(f"/api/models/{key}", headers=h)
                assert r.status == 204
                r = await client.delete(f"/api/models/{key}", headers=h)
                assert r.status == 404

        run_async(scenario())
    finally:
        db.close()


def test_http_presets_crud(tmp_path: Path) -> None:
    """预设 HTTP：kind 过滤、创建 201、更新、重名冲突 409、删除 204；迁移带测活提示词种子。"""
    app, db = _app(tmp_path)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/api/presets?kind=channels.probe_prompt", headers=h)
                seeded = await r.json()
                assert r.status == 200 and seeded["total"] == 10
                assert {row["name"] for row in seeded["items"]} >= {
                    "模型能力概览",
                    "代码审查",
                    "JSON结构化输出",
                }
                assert seeded["items"][0]["format"] == "text"

                r = await client.get("/api/presets?kind=channels.headers", headers=h)
                seeded_headers = await r.json()
                assert r.status == 200 and seeded_headers["total"] == 5
                assert {row["name"] for row in seeded_headers["items"]} == {
                    "Kymido",
                    "Claude Code",
                    "Codex",
                    "opencode",
                    "Antigravity",
                }
                assert all(row["format"] == "headers" for row in seeded_headers["items"])
                antigravity = next(row for row in seeded_headers["items"] if row["name"] == "Antigravity")
                assert "antigravity/hub/" in antigravity["body"]

                r = await client.post("/api/presets", json={"kind": "channels.headers", "name": "h", "body": '{"X":"1"}', "format": "headers"}, headers=h)
                assert r.status == 201
                key = (await r.json())["key"]
                r = await client.post("/api/presets", json={"kind": "channels.headers", "name": "h"}, headers=h)
                assert r.status == 409 and (await r.json())["code"] == "name_taken"
                r = await client.post("/api/presets", json={"kind": "k", "name": "n", "body": "[]", "format": "headers"}, headers=h)
                assert r.status == 400 and (await r.json())["code"] == "bad_body"

                r = await client.get("/api/presets?kind=channels.headers", headers=h)
                body = await r.json()
                assert body["total"] == 6 and any(row["name"] == "h" for row in body["items"])

                r = await client.put(f"/api/presets/{key}", json={"name": "renamed"}, headers=h)
                assert r.status == 200 and (await r.json())["name"] == "renamed"
                r = await client.delete(f"/api/presets/{key}", headers=h)
                assert r.status == 204
                r = await client.delete(f"/api/presets/{key}", headers=h)
                assert r.status == 404

        run_async(scenario())
    finally:
        db.close()


def test_http_log_endpoints(tmp_path: Path) -> None:
    """用量日志 HTTP：trend / top / channel-stats 返回聚合数组；非法 by 返回 400。"""
    app, db = _app(tmp_path)
    try:
        db.execute(
            "INSERT INTO usage_logs (user_key, token_key, channel_key, model, prompt, completion, total_tokens, duration_ms, first_token_ms, is_stream, status_code, created_at) "
            "VALUES ('u1','tok','ch-a','gpt-a',10,5,15,400,100,1,200,'2026-12-02T10:00:00Z')"
        )

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/api/log/trend?granularity=day&start=2026-12-02T00:00:00Z&end=2026-12-02T23:59:59Z", headers=h)
                assert r.status == 200
                items = await r.json()
                assert len(items) == 1 and items[0]["bucket"] == "2026-12-02" and items[0]["tokens"] == 15

                r = await client.get("/api/log/top?by=model&start=2026-12-02T00:00:00Z", headers=h)
                assert r.status == 200 and (await r.json())[0]["name"] == "gpt-a"
                r = await client.get("/api/log/top?by=channel", headers=h)
                assert r.status == 400 and (await r.json())["code"] == "bad_request"

                r = await client.get("/api/log/channel-stats", headers=h)
                assert r.status == 200 and (await r.json())[0]["channel_key"] == "ch-a"

        run_async(scenario())
    finally:
        db.close()


def test_http_monitor_endpoints(tmp_path: Path) -> None:
    """探活 HTTP：概览、历史（缺失 404）、手动探活（mock 上游探测）。"""
    app, db = _app(tmp_path)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.post("/api/channel", json={"name": "c1", "base_url": "https://api.example.com", "models": ["m1"]}, headers=h)
                key = (await r.json())["key"]
                r = await client.get("/api/monitor", headers=h)
                assert r.status == 200
                page = await r.json()
                assert page["total"] == 1 and page["items"][0]["availability"] is None
                r = await client.get("/api/monitor/missing", headers=h)
                assert r.status == 404

                import g2_model.monitor_service as monitor_mod
                from g2_model.upstream_probe import ProbeResult

                original = monitor_mod.probe_channel
                captured: dict[str, Any] = {}

                def fake_probe(*args: Any, **kwargs: Any) -> ProbeResult:
                    captured["prompt"] = kwargs.get("prompt", "")
                    return ProbeResult(True, 200, 33, "", "m1")

                monitor_mod.probe_channel = fake_probe  # type: ignore[assignment]
                try:
                    r = await client.post(f"/api/monitor/{key}", json={"prompt": "回复：好"}, headers=h)
                    assert r.status == 200
                    body = await r.json()
                    assert body["ok"] and body["status"] == "ok" and body["latency_ms"] == 33
                    assert captured["prompt"] == "回复：好"
                    r = await client.post(
                        "/api/monitor/probe",
                        json={"channel_type": "openai", "base_url": "https://api.example.com", "api_key": "sk", "model": "m1", "prompt": "ping"},
                        headers=h,
                    )
                    assert r.status == 200
                    draft = await r.json()
                    assert draft["ok"] and draft["latency_ms"] == 33 and draft["model"] == "m1"
                    assert captured["prompt"] == "ping"
                    r = await client.post("/api/monitor/probe", json={"base_url": "", "model": "m1"}, headers=h)
                    assert r.status == 400 and (await r.json())["code"] == "bad_request"
                finally:
                    monitor_mod.probe_channel = original  # type: ignore[assignment]

                r = await client.get(f"/api/monitor/{key}", headers=h)
                assert r.status == 200
                view = await r.json()
                assert view["history_total"] == 1 and view["availability"]["ok_count"] == 1

        run_async(scenario())
    finally:
        db.close()


def test_http_admin_requires_admin_role(tmp_path: Path) -> None:
    """管理面路由需要管理员角色：viewer 访问 /api/channel 返回 403。"""
    app, db = _app(tmp_path, auth=_ViewerAuth())
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                r = await client.get("/api/channel", headers={"Authorization": "Bearer dev"})
                assert r.status == 403 and (await r.json())["code"] == "forbidden"

        run_async(scenario())
    finally:
        db.close()
