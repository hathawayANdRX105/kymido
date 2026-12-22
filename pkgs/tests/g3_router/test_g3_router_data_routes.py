"""g3_router.data_routes：/v1 与 /v1beta 数据面路由（协议解析、流式写回、错误信封、Retry-After）。"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from g0_core.catalog_types import (
    BASELINE_GROUP,
    Catalog,
    ChannelKey,
    ChannelRecord,
    ChannelSettings,
    RouteUnitRecord,
)
from g0_core.http.application import create_app
from g0_core.http.routes import Access
from g1_model_request.forward import AllCandidatesUnavailable, Forwarder
from g1_model_request.routing import AttemptOutcome, AttemptReport, HealthTable
from g3_router.data_routes import FORWARDER_KEY, ROUTES, _unavailable_response


@dataclass
class Upstream:
    """假上游：记录收到的请求并按预设返回状态、内容类型与字节体。"""

    status: int = 200
    content_type: str = "application/json"
    body: bytes = b"{}"
    headers: dict[str, str] = field(default_factory=dict)
    requests: list[dict[str, Any]] = field(default_factory=list)

    def make_app(self) -> web.Application:
        """构造假上游应用。"""
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self._handle)
        return app

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        body = await request.read()
        self.requests.append(
            {
                "method": request.method,
                "path": request.path,
                "query": request.query_string,
                "headers": {name.lower(): value for name, value in request.headers.items()},
                "body": body,
            }
        )
        response = web.StreamResponse(status=self.status, headers={"Content-Type": self.content_type, **self.headers})
        await response.prepare(request)
        if self.body:
            await response.write(self.body)
        await response.write_eof()
        return response


def make_catalog(base_url: str, *, provider: str = "openai") -> Catalog:
    """构造只有一个渠道/一个路由单元的目录。"""
    channel = ChannelRecord(
        key="c1",
        name="c1",
        provider_type=provider,
        base_url=base_url,
        keys=(ChannelKey(0, "sk-test"),),
        max_concurrency=32,
        status=1,
        settings=ChannelSettings(),
    )
    unit = RouteUnitRecord(
        key="c1/0/alias",
        group=BASELINE_GROUP,
        public_model="alias",
        channel_key="c1",
        key_index=0,
        upstream_model="real-model",
        weight=1,
        status=1,
    )
    return Catalog(channels=(channel,), units=(unit,))


def make_app(catalog: Catalog, health: HealthTable | None = None) -> web.Application:
    """构造只挂数据面路由的测试应用。"""
    app = create_app(ROUTES)
    forwarder = Forwarder(lambda: catalog)
    if health is not None:
        forwarder = Forwarder(lambda: catalog, health=health)
    app[FORWARDER_KEY] = forwarder
    return app


def run(coro: Any) -> Any:
    """在测试里同步执行一个协程。"""
    return asyncio.run(coro)


def test_data_routes_are_public() -> None:
    """数据面路由全部为 PUBLIC（不做鉴权闸），且覆盖四种协议与 passthrough。"""
    assert all(route.access is Access.PUBLIC for route in ROUTES)
    paths = {route.path for route in ROUTES}
    assert {
        "/v1/chat/completions",
        "/v1/responses",
        "/v1/messages",
        "/v1beta/models/{model_action}",
        "/v1/{tail:.*}",
    } <= paths


def test_data_route_chat_forwards_to_upstream() -> None:
    """POST /v1/chat/completions：读取原始体、转发到上游并写回 JSON 响应。"""

    async def scenario() -> None:
        upstream = Upstream(
            body=json.dumps(
                {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "hi"}}]}
            ).encode()
        )
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            catalog = make_catalog(str(upstream_server.make_url("/")).rstrip("/"))
            async with TestClient(TestServer(make_app(catalog))) as client:
                r = await client.post(
                    "/v1/chat/completions",
                    json={"model": "alias", "messages": [{"role": "user", "content": "hi"}]},
                )
                assert r.status == 200
                assert (await r.json())["choices"][0]["message"]["content"] == "hi"
                seen = upstream.requests[0]
                assert seen["method"] == "POST" and seen["path"] == "/v1/chat/completions"
                assert seen["headers"]["authorization"] == "Bearer sk-test"
                assert json.loads(seen["body"])["model"] == "real-model"
        finally:
            await upstream_server.close()

    run(scenario())


def test_data_route_streams_sse_passthrough() -> None:
    """同协议流式：上游 text/event-stream 的字节与内容类型原样写回。"""

    async def scenario() -> None:
        sse = b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n\n'
        upstream = Upstream(content_type="text/event-stream", body=sse)
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            catalog = make_catalog(str(upstream_server.make_url("/")).rstrip("/"))
            async with TestClient(TestServer(make_app(catalog))) as client:
                r = await client.post(
                    "/v1/chat/completions",
                    json={"model": "alias", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
                )
                assert r.status == 200
                assert r.headers["Content-Type"].startswith("text/event-stream")
                assert await r.read() == sse
        finally:
            await upstream_server.close()

    run(scenario())


def test_data_route_messages_to_chat_upstream() -> None:
    """POST /v1/messages：跨协议转到 chat 上游，chat 响应再编码回 anthropic messages。"""

    async def scenario() -> None:
        upstream = Upstream(
            body=json.dumps(
                {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "from chat"}}]}
            ).encode()
        )
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            catalog = make_catalog(str(upstream_server.make_url("/")).rstrip("/"), provider="openai")
            async with TestClient(TestServer(make_app(catalog))) as client:
                r = await client.post(
                    "/v1/messages",
                    json={"model": "alias", "max_tokens": 16, "messages": [{"role": "user", "content": "hi"}]},
                )
                assert r.status == 200
                answer = await r.json()
                assert answer["content"][0] == {"type": "text", "text": "from chat"}
                assert answer["stop_reason"] == "end_turn"
                sent = json.loads(upstream.requests[0]["body"])
                assert sent["model"] == "real-model"
                assert sent["messages"][0] == {"role": "user", "content": "hi"}
        finally:
            await upstream_server.close()

    run(scenario())


def test_data_route_streams_transcoded_sse() -> None:
    """跨协议流式：chat 流式入站，anthropic 上游 SSE 转成 chat SSE 并补 [DONE]。"""

    async def scenario() -> None:
        upstream_sse = (
            b'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hi"}}\n\n'
            b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"}}\n\n'
            b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
        )
        upstream = Upstream(content_type="text/event-stream", body=upstream_sse)
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            catalog = make_catalog(str(upstream_server.make_url("/")).rstrip("/"), provider="anthropic")
            async with TestClient(TestServer(make_app(catalog))) as client:
                r = await client.post(
                    "/v1/chat/completions",
                    json={"model": "alias", "stream": True, "messages": [{"role": "user", "content": "hi"}]},
                )
                assert r.status == 200
                assert r.headers["Content-Type"].startswith("text/event-stream")
                raw = await r.read()
                assert b"data: [DONE]" in raw
                frames = [json.loads(line[len("data: ") :]) for line in raw.decode().splitlines() if line.startswith("data: ") and "[DONE]" not in line]
                assert frames[0]["choices"][0]["delta"]["content"] == "hi"
                assert any(frame["choices"][0].get("finish_reason") == "stop" for frame in frames if frame.get("choices"))
        finally:
            await upstream_server.close()

    run(scenario())


def test_data_route_gemini_generate_content() -> None:
    """POST /v1beta/models/{model}:generateContent：模型名取自 URL，认证头与上游 URL 正确。"""

    async def scenario() -> None:
        upstream = Upstream(
            body=json.dumps(
                {"candidates": [{"content": {"parts": [{"text": "hello"}]}, "finishReason": "STOP"}]}
            ).encode()
        )
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            catalog = make_catalog(str(upstream_server.make_url("/")).rstrip("/"), provider="gemini")
            async with TestClient(TestServer(make_app(catalog))) as client:
                r = await client.post(
                    "/v1beta/models/alias:generateContent",
                    json={"contents": [{"role": "user", "parts": [{"text": "hi"}]}]},
                )
                assert r.status == 200
                assert (await r.json())["candidates"][0]["content"]["parts"][0]["text"] == "hello"
                seen = upstream.requests[0]
                assert seen["path"] == "/v1beta/models/real-model:generateContent"
                assert seen["headers"]["x-goog-api-key"] == "sk-test"
        finally:
            await upstream_server.close()

    run(scenario())


def test_data_route_gemini_stream_generate_content() -> None:
    """POST /v1beta/models/{model}:streamGenerateContent：上游路径带 alt=sse 并原样回写 SSE。"""

    async def scenario() -> None:
        sse = b'data: {"candidates":[{"content":{"parts":[{"text":"hi"}]}}]}\n\n'
        upstream = Upstream(content_type="text/event-stream", body=sse)
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            catalog = make_catalog(str(upstream_server.make_url("/")).rstrip("/"), provider="google")
            async with TestClient(TestServer(make_app(catalog))) as client:
                r = await client.post(
                    "/v1beta/models/alias:streamGenerateContent",
                    json={"contents": [{"role": "user", "parts": [{"text": "hi"}]}]},
                )
                assert r.status == 200
                assert await r.read() == sse
                seen = upstream.requests[0]
                assert seen["path"] == "/v1beta/models/real-model:streamGenerateContent"
                assert seen["query"] == "alt=sse"
        finally:
            await upstream_server.close()

    run(scenario())


def test_data_route_passthrough_keeps_path_and_query() -> None:
    """未列出的 /v1 路径按 passthrough 转发：路径、查询串与请求体保持。"""

    async def scenario() -> None:
        upstream = Upstream(body=b'{"data":[]}')
        upstream_server = TestServer(upstream.make_app())
        await upstream_server.start_server()
        try:
            catalog = make_catalog(str(upstream_server.make_url("/")).rstrip("/"))
            async with TestClient(TestServer(make_app(catalog))) as client:
                r = await client.post("/v1/embeddings?x=1", json={"model": "alias", "input": "hi"})
                assert r.status == 200
                seen = upstream.requests[0]
                assert seen["path"] == "/v1/embeddings" and seen["query"] == "x=1"
                assert json.loads(seen["body"]) == {"model": "alias", "input": "hi"}
        finally:
            await upstream_server.close()

    run(scenario())


def test_data_route_validation_errors() -> None:
    """缺 model / 跨协议请求体非法 → 400；未知模型 → 404 no_candidate；未知 gemini 动作 → 404 not_found。"""

    async def scenario() -> None:
        catalog = make_catalog("http://127.0.0.1:1")
        async with TestClient(TestServer(make_app(catalog))) as client:
            r = await client.post("/v1/chat/completions", json={"messages": []})
            assert r.status == 400
            assert (await r.json())["error"]["code"] == "bad_request"

            r = await client.post("/v1/chat/completions", json={"model": "missing", "messages": []})
            assert r.status == 404
            assert (await r.json())["error"]["code"] == "no_candidate"

            r = await client.post("/v1beta/models/alias:countTokens", json={"contents": []})
            assert r.status == 404
            assert (await r.json())["error"]["code"] == "not_found"

            r = await client.post("/v1/messages", json={"model": "alias", "messages": "not-a-list"})
            assert r.status == 400
            assert (await r.json())["error"]["code"] == "bad_request"

    run(scenario())


def test_data_route_upstream_errors_map_to_statuses() -> None:
    """上游 401 → 401 invalid_api_key；上游 500 → 502 upstream_error。"""

    async def scenario() -> None:
        unauthorized = Upstream(status=401, body=b'{"error":{"message":"bad key"}}')
        unauthorized_server = TestServer(unauthorized.make_app())
        await unauthorized_server.start_server()
        failing = Upstream(status=500, body=b'{"error":{"message":"boom"}}')
        failing_server = TestServer(failing.make_app())
        await failing_server.start_server()
        try:
            unauthorized_catalog = make_catalog(str(unauthorized_server.make_url("/")).rstrip("/"))
            async with TestClient(TestServer(make_app(unauthorized_catalog))) as client:
                r = await client.post("/v1/chat/completions", json={"model": "alias", "messages": []})
                assert r.status == 401
                assert (await r.json())["error"]["code"] == "invalid_api_key"

            failing_catalog = make_catalog(str(failing_server.make_url("/")).rstrip("/"))
            async with TestClient(TestServer(make_app(failing_catalog))) as client:
                r = await client.post("/v1/chat/completions", json={"model": "alias", "messages": []})
                assert r.status == 502
                body = await r.json()
                assert body["error"]["code"] == "upstream_error"
                assert "500" in body["error"]["message"]
        finally:
            await unauthorized_server.close()
            await failing_server.close()

    run(scenario())


def test_data_route_all_unavailable_returns_429_with_retry_after() -> None:
    """全部候选冷却中：429 rate_limited + Retry-After；无剩余冷却时 503。"""

    async def scenario() -> None:
        health = HealthTable()
        health.record("c1/0/alias", AttemptReport(AttemptOutcome.FATAL))
        catalog = make_catalog("http://127.0.0.1:1")
        async with TestClient(TestServer(make_app(catalog, health=health))) as client:
            r = await client.post("/v1/chat/completions", json={"model": "alias", "messages": []})
            assert r.status == 429
            assert (await r.json())["error"]["code"] == "rate_limited"
            assert int(r.headers["Retry-After"]) >= 1
        no_wait = _unavailable_response(AllCandidatesUnavailable(0))
        assert no_wait.status == 503
        assert "Retry-After" not in no_wait.headers

    run(scenario())
