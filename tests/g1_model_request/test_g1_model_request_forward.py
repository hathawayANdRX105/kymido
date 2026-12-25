"""g1_model_request.forward：同协议透传、跨协议转码、流式、认证头、健康与换候选重试。"""

from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass, field
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from g0_core.catalog_types import (
    BASELINE_GROUP,
    Catalog,
    ChannelKey,
    ChannelRecord,
    ChannelSettings,
    RouteUnitRecord,
)
from g0_core.harness_types.model_contract import ModelCallError, Request, RequestConfig, Thinking
from g0_core.harness_types.record import Input, Record
from g1_model_request.forward import (
    AllCandidatesUnavailable,
    Forwarder,
    ForwarderBackend,
    InvalidRequest,
    ModelNotFound,
    UsageRecord,
    encode_upstream_body,
    extract_model,
    extract_model_from_path,
    is_reasoning_effort_rejection,
    parse_retry_after_ms,
    rewrite_model,
    wants_stream,
    without_reasoning_effort,
)
from g1_model_request.openai_model import OpenAiConfig, OpenAiModel
from g1_model_request.protocol.ir import Protocol
from g1_model_request.routing import AttemptOutcome, AttemptReport, HealthTable
from g1_model_request import upstream
from g1_model_request.upstream import (
    append_auth_and_custom_headers,
    build_passthrough_url,
    build_request_url,
    headers_from_settings,
)


@dataclass
class Recorded:
    """假上游收到的一次请求。"""

    method: str
    path: str
    query: str
    headers: dict[str, str]
    body: bytes


@dataclass
class FakeUpstream:
    """假上游：记录请求并按预设返回状态、内容类型与字节体；`queued` 可按请求顺序覆盖。"""

    status: int = 200
    content_type: str = "application/json"
    body: bytes = b"{}"
    headers: dict[str, str] = field(default_factory=dict)
    delay: float = 0.0
    queued: list[tuple[int, str, bytes]] = field(default_factory=list)
    requests: list[Recorded] = field(default_factory=list)
    app: web.Application = field(init=False)

    def __post_init__(self) -> None:
        self.app = web.Application()
        self.app.router.add_route("*", "/{tail:.*}", self._handle)

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        body = await request.read()
        self.requests.append(
            Recorded(
                method=request.method,
                path=request.path,
                query=request.query_string,
                headers={name.lower(): value for name, value in request.headers.items()},
                body=body,
            )
        )
        if self.delay:
            await asyncio.sleep(self.delay)
        status, content_type, payload = self.status, self.content_type, self.body
        if self.queued:
            status, content_type, payload = self.queued.pop(0)
        try:
            response = web.StreamResponse(status=status, headers={"Content-Type": content_type, **self.headers})
            await response.prepare(request)
            if payload:
                await response.write(payload)
            await response.write_eof()
            return response
        except (ConnectionResetError, asyncio.CancelledError):
            return web.Response(status=499)


async def start_upstream(upstream: FakeUpstream) -> tuple[TestServer, str]:
    """启动假上游并返回 (server, base_url)。"""
    server = TestServer(upstream.app)
    await server.start_server()
    return server, str(server.make_url("/")).rstrip("/")


def make_channel(
    key: str,
    base_url: str,
    *,
    provider: str = "openai",
    keys: tuple[str, ...] = ("sk-1",),
    fallback: bool = False,
    headers: dict[str, str] | None = None,
) -> ChannelRecord:
    """构造一个启用的渠道记录。"""
    return ChannelRecord(
        key=key,
        name=key,
        provider_type=provider,
        base_url=base_url,
        keys=tuple(ChannelKey(index, secret) for index, secret in enumerate(keys)),
        max_concurrency=32,
        status=1,
        settings=ChannelSettings(fallback=fallback, headers=headers or {}),
    )


def make_unit(
    channel_key: str,
    *,
    alias: str = "alias",
    upstream_model: str = "real-model",
    key_index: int = 0,
    weight: int = 1,
    selector: str | None = "sequential",
) -> RouteUnitRecord:
    """构造一个路由单元。"""
    return RouteUnitRecord(
        key=f"{channel_key}/{key_index}/{alias}",
        group=BASELINE_GROUP,
        public_model=alias,
        channel_key=channel_key,
        key_index=key_index,
        upstream_model=upstream_model,
        weight=weight,
        status=1,
        selector=selector,
    )


def run(coro: Any) -> Any:
    """在测试里同步执行一个协程。"""
    return asyncio.run(coro)


def chat_body(model: str = "alias", *, stream: bool = False) -> bytes:
    """最小 chat 请求体。"""
    payload: dict[str, Any] = {"model": model, "messages": [{"role": "user", "content": "hi"}]}
    if stream:
        payload["stream"] = True
    return json.dumps(payload).encode()


def sse_frames(raw: bytes) -> list[dict[str, Any]]:
    """把 SSE 字节流里每个 `data:` 帧解析成对象（忽略 [DONE]）。"""
    frames: list[dict[str, Any]] = []
    for line in raw.decode().splitlines():
        if not line.startswith("data: "):
            continue
        data = line[len("data: ") :]
        if data == "[DONE]":
            continue
        frames.append(json.loads(data))
    return frames


# ---- 纯函数 ----


def test_upstream_url_builders() -> None:
    """按协议拼上游 URL：/v1 结尾不重复拼、Gemini 流式带 alt=sse、passthrough 保留路径与查询串。"""
    assert build_request_url("https://api.openai.com/v1", Protocol.CHAT, "m") == "https://api.openai.com/v1/chat/completions"
    assert build_request_url("https://api.openai.com", Protocol.RESPONSES, "m") == "https://api.openai.com/v1/responses"
    assert build_request_url("https://api.anthropic.com/", Protocol.MESSAGES, "m") == "https://api.anthropic.com/v1/messages"
    assert (
        build_request_url("https://g.example", Protocol.GEMINI, "gemini-2.5-pro", stream=True)
        == "https://g.example/v1beta/models/gemini-2.5-pro:streamGenerateContent?alt=sse"
    )
    assert (
        build_request_url("https://g.example/v1beta", Protocol.GEMINI, "gemini-2.5-pro")
        == "https://g.example/v1beta/models/gemini-2.5-pro:generateContent"
    )
    assert build_request_url("https://raw.example", Protocol.PASSTHROUGH) == "https://raw.example"
    assert build_passthrough_url("https://raw.example/v0", "/v1/embeddings", "a=1") == "https://raw.example/v0/v1/embeddings?a=1"


def test_header_helpers_and_auth_override() -> None:
    """认证头按协议派生；自定义头（含 ChannelSettings）覆盖同名认证头。"""
    from g0_core.catalog_types import ChannelSettings

    assert headers_from_settings(ChannelSettings(headers={"X-A": "1"})) == [("X-A", "1")]
    assert headers_from_settings({"headers": {"X-A": "1", "X-B": 2}}) == [("X-A", "1")]
    chat = append_auth_and_custom_headers(Protocol.CHAT, "sk", [], include_content_type=True)
    assert chat == {"content-type": "application/json", "authorization": "Bearer sk", "user-agent": upstream.DEFAULT_USER_AGENT}
    gemini = append_auth_and_custom_headers(Protocol.GEMINI, "g", [], include_content_type=False)
    assert gemini == {"x-goog-api-key": "g", "user-agent": upstream.DEFAULT_USER_AGENT}
    override = append_auth_and_custom_headers(Protocol.CHAT, "sk", [("Authorization", "Bearer custom"), ("User-Agent", "cli/1")], include_content_type=False)
    assert override == {"Authorization": "Bearer custom", "User-Agent": "cli/1"}


def test_request_helpers() -> None:
    """模型名/流式标志提取、同协议模型改写与跨协议请求体转码。"""
    assert extract_model(chat_body("alias")) == "alias"
    assert extract_model(b"not json") is None
    assert extract_model_from_path("/v1beta/models/gemini-2.5-pro:generateContent") == "gemini-2.5-pro"
    assert extract_model_from_path("/v1beta/models/g:streamGenerateContent") == "g"
    assert extract_model_from_path("/v1/chat/completions") is None
    assert wants_stream(Protocol.CHAT, chat_body(stream=True), "/v1/chat/completions")
    assert not wants_stream(Protocol.CHAT, chat_body(), "/v1/chat/completions")
    assert wants_stream(Protocol.GEMINI, b"{}", "/v1beta/models/g:streamGenerateContent")
    assert not wants_stream(Protocol.GEMINI, b"{}", "/v1beta/models/g:generateContent")

    original = b'{"model": "alias", "messages": []}'
    assert rewrite_model(original, "alias") == original
    assert json.loads(rewrite_model(original, "real"))["model"] == "real"
    assert rewrite_model(b"not json", "real") == b"not json"
    assert rewrite_model(b'{"contents": []}', "real") == b'{"contents": []}'
    assert encode_upstream_body((Protocol.PASSTHROUGH, Protocol.CHAT), original, "real") == original

    streaming = b'{"model":"alias","stream":true,"messages":[]}'
    with_usage = json.loads(rewrite_model(streaming, "alias", include_stream_usage=True))
    assert with_usage["stream_options"] == {"include_usage": True}
    explicit = b'{"model":"alias","stream":true,"stream_options":{"include_usage":false}}'
    assert rewrite_model(explicit, "alias", include_stream_usage=True) == explicit
    assert rewrite_model(original, "alias", include_stream_usage=True) == original
    cross = json.loads(encode_upstream_body((Protocol.CHAT, Protocol.MESSAGES), streaming, "claude-real", stream=True))
    assert cross["stream"] is True

    converted = json.loads(encode_upstream_body((Protocol.CHAT, Protocol.MESSAGES), chat_body("alias"), "claude-real"))
    assert converted["model"] == "claude-real"
    assert converted["messages"][0]["content"][0]["text"] == "hi"

    assert parse_retry_after_ms("2") == 2000
    assert parse_retry_after_ms("") is None
    assert parse_retry_after_ms("not a value") is None
    assert parse_retry_after_ms("Wed, 21 Oct 2015 07:28:00 GMT", now_ms=0) == 1445412480000


# ---- 用量日志 ----


def test_forward_reports_usage_for_streaming_chat() -> None:
    """流式 chat 转发自动注入 stream_options.include_usage，并从 SSE 的 usage 块报告 UsageRecord。"""

    async def scenario() -> None:
        sse = (
            b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
            b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            b'data: {"choices":[],"usage":{"prompt_tokens":11,"completion_tokens":7,"total_tokens":18}}\n\n'
            b"data: [DONE]\n\n"
        )
        upstream = FakeUpstream(content_type="text/event-stream", body=sse)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url)
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", alias="alias", upstream_model="real-model"),))
            records: list[UsageRecord] = []
            forwarder = Forwarder(lambda: catalog, on_usage=records.append)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body("alias", stream=True))
            await result.collect()
            sent = json.loads(upstream.requests[0].body)
            assert sent["stream_options"] == {"include_usage": True}
            assert len(records) == 1
            record = records[0]
            assert record.model == "alias" and record.channel_key == "c1"
            assert (record.prompt_tokens, record.completion_tokens, record.total_tokens) == (11, 7, 18)
            assert record.status_code == 200 and record.is_stream is True
            assert record.duration_ms >= 0 and record.first_token_ms >= 0
        finally:
            await server.close()

    run(scenario())


def test_forward_reports_usage_for_non_streaming_and_failures() -> None:
    """非流式成功报告响应里的 usage；上游失败也报告一条带状态码的零用量记录。"""

    async def scenario() -> None:
        ok_upstream = FakeUpstream(
            body=b'{"choices":[{"finish_reason":"stop","message":{"content":"hi"}}],"usage":{"prompt_tokens":5,"completion_tokens":3,"total_tokens":8}}'
        )
        ok_server, ok_url = await start_upstream(ok_upstream)
        fail_upstream = FakeUpstream(status=500, body=b'{"error":{"message":"boom"}}')
        fail_server, fail_url = await start_upstream(fail_upstream)
        try:
            records: list[UsageRecord] = []
            catalog = Catalog(
                channels=(make_channel("ok", ok_url), make_channel("bad", fail_url)),
                units=(make_unit("ok"), make_unit("bad")),
            )
            forwarder = Forwarder(lambda: catalog, on_usage=records.append)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            await result.collect()
            assert len(records) == 1
            assert records[0].status_code == 200
            assert (records[0].prompt_tokens, records[0].completion_tokens, records[0].total_tokens) == (5, 3, 8)
            assert records[0].is_stream is False

            failed_catalog = Catalog(channels=(make_channel("bad", fail_url),), units=(make_unit("bad"),))
            failed_records: list[UsageRecord] = []
            failed = Forwarder(lambda: failed_catalog, on_usage=failed_records.append, max_attempts=1)
            with pytest.raises(ModelCallError):
                await failed.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            assert len(failed_records) == 1
            assert failed_records[0].status_code == 500
            assert failed_records[0].total_tokens == 0
        finally:
            await ok_server.close()
            await fail_server.close()

    run(scenario())


# ---- 同协议透传 ----


def test_forward_same_protocol_rewrites_model_and_passes_headers() -> None:
    """同协议转发：/v1/chat/completions、Bearer、自定义头，model 改成上游模型，其余字段不变。"""

    async def scenario() -> None:
        upstream = FakeUpstream(body=b'{"ok":true}')
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url, keys=("sk-1",), headers={"X-Custom": "yes"})
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", alias="alias", upstream_model="real-model"),))
            forwarder = Forwarder(lambda: catalog)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body("alias"))
            assert result.status == 200 and result.content_type == "application/json"
            assert await result.collect() == b'{"ok":true}'
            seen = upstream.requests[0]
            assert seen.method == "POST" and seen.path == "/v1/chat/completions" and seen.query == ""
            assert seen.headers["authorization"] == "Bearer sk-1"
            assert seen.headers["x-custom"] == "yes"
            assert seen.headers["content-type"] == "application/json"
            forwarded = json.loads(seen.body)
            assert forwarded["model"] == "real-model"
            assert forwarded["messages"] == [{"role": "user", "content": "hi"}]
        finally:
            await server.close()

    run(scenario())


def test_forward_same_protocol_keeps_bytes_when_model_matches() -> None:
    """同协议且上游模型与请求 model 相同时，原始请求字节原样转发。"""

    async def scenario() -> None:
        upstream = FakeUpstream(body=b"{}")
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url)
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", alias="real-model", upstream_model="real-model"),))
            forwarder = Forwarder(lambda: catalog)
            body = b'{"model": "real-model",  "messages": [{"role": "user", "content": "hi"}]}'
            await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=body)
            assert upstream.requests[0].body == body
        finally:
            await server.close()

    run(scenario())


def test_forward_same_protocol_streams_sse_passthrough() -> None:
    """同协议流式：上游 text/event-stream 分块原样流过。"""

    async def scenario() -> None:
        sse_body = b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n\n'
        upstream = FakeUpstream(content_type="text/event-stream", body=sse_body)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url)
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", upstream_model="alias"),))
            forwarder = Forwarder(lambda: catalog)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body("alias", stream=True))
            assert result.status == 200 and result.content_type == "text/event-stream"
            collected = await result.collect()
            assert collected == sse_body
        finally:
            await server.close()

    run(scenario())


# ---- 跨协议 ----


def test_forward_cross_protocol_chat_to_messages() -> None:
    """跨协议非流式：chat 入站 → anthropic 上游（/v1/messages + x-api-key），响应转回 chat。"""

    async def scenario() -> None:
        upstream_body = json.dumps(
            {
                "content": [{"type": "text", "text": "hello back"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 3, "output_tokens": 2},
            }
        ).encode()
        upstream = FakeUpstream(body=upstream_body)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url, provider="anthropic", keys=("sk-ant",))
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", upstream_model="claude-real"),))
            forwarder = Forwarder(lambda: catalog)
            body = json.dumps(
                {
                    "model": "alias",
                    "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}],
                }
            ).encode()
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=body)
            assert result.status == 200 and result.content_type == "application/json"
            seen = upstream.requests[0]
            assert seen.path == "/v1/messages"
            assert seen.headers["x-api-key"] == "sk-ant"
            assert seen.headers["anthropic-version"] == "2023-06-01"
            sent = json.loads(seen.body)
            assert sent["model"] == "claude-real"
            assert sent["system"] == "sys"
            assert sent["messages"][0]["content"][0]["text"] == "hi"
            answer = json.loads(await result.collect())
            assert answer["choices"][0]["message"]["content"] == "hello back"
            assert answer["choices"][0]["finish_reason"] == "stop"
        finally:
            await server.close()

    run(scenario())


def test_forward_cross_protocol_stream_messages_to_chat() -> None:
    """跨协议流式：anthropic SSE 事件转成 chat SSE，末尾补 [DONE]。"""

    async def scenario() -> None:
        upstream_sse = (
            b'event: message_start\ndata: {"type":"message_start","message":{"id":"m1","usage":{"input_tokens":1}}}\n\n'
            b'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hi"}}\n\n'
            b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":1}}\n\n'
            b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
        )
        upstream = FakeUpstream(content_type="text/event-stream", body=upstream_sse)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url, provider="anthropic")
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", upstream_model="claude-real"),))
            forwarder = Forwarder(lambda: catalog)
            body = json.dumps(
                {
                    "model": "alias",
                    "stream": True,
                    "messages": [{"role": "user", "content": "hi"}],
                }
            ).encode()
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=body)
            assert result.status == 200 and result.content_type == "text/event-stream"
            raw = await result.collect()
            assert b"data: [DONE]" in raw
            frames = sse_frames(raw)
            text_frames = [f for f in frames if f.get("choices") and f["choices"][0].get("delta", {}).get("content") == "hi"]
            assert len(text_frames) == 1
            finish_frames = [f for f in frames if f.get("choices") and f["choices"][0].get("finish_reason")]
            assert finish_frames and finish_frames[0]["choices"][0]["finish_reason"] == "stop"
        finally:
            await server.close()

    run(scenario())


def test_forward_cross_protocol_chat_to_responses_and_responses_to_chat() -> None:
    """chat 入站 → responses 上游；responses 入站 → chat 上游，两个方向都能转码。"""

    async def scenario() -> None:
        responses_answer = json.dumps(
            {
                "status": "completed",
                "output": [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "from responses"}]}],
                "usage": {"input_tokens": 2, "output_tokens": 1, "total_tokens": 3},
            }
        ).encode()
        responses_upstream = FakeUpstream(body=responses_answer)
        responses_server, responses_url = await start_upstream(responses_upstream)
        chat_answer = json.dumps(
            {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "from chat"}}]}
        ).encode()
        chat_upstream = FakeUpstream(body=chat_answer)
        chat_server, chat_url = await start_upstream(chat_upstream)
        try:
            catalog = Catalog(
                channels=(
                    make_channel("resp", responses_url, provider="openai-responses"),
                    make_channel("chat", chat_url, provider="openai"),
                ),
                units=(
                    make_unit("resp", alias="alias-r", upstream_model="gpt-real"),
                    make_unit("chat", alias="alias-c", upstream_model="gpt-real"),
                ),
            )
            forwarder = Forwarder(lambda: catalog)

            first = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body("alias-r"))
            assert first.status == 200
            assert json.loads(await first.collect())["choices"][0]["message"]["content"] == "from responses"
            seen = responses_upstream.requests[0]
            assert seen.path == "/v1/responses"
            sent = json.loads(seen.body)
            assert sent["model"] == "gpt-real" and sent["input"][0]["content"][0]["text"] == "hi"

            second = await forwarder.forward(
                method="POST",
                protocol=Protocol.RESPONSES,
                body=json.dumps({"model": "alias-c", "input": "hi"}).encode(),
            )
            assert second.status == 200
            answer = json.loads(await second.collect())
            assert answer["output"][0]["type"] == "message"
            assert answer["output"][0]["content"][0]["text"] == "from chat"
            assert chat_upstream.requests[0].path == "/v1/chat/completions"
            assert json.loads(chat_upstream.requests[0].body)["messages"][0] == {"role": "user", "content": "hi"}
        finally:
            await responses_server.close()
            await chat_server.close()

    run(scenario())


def test_forward_gemini_url_headers_and_cross_stream() -> None:
    """Gemini：URL 用上游模型与 :streamGenerateContent?alt=sse，x-goog-api-key 认证，响应跨协议转回 chat。"""

    async def scenario() -> None:
        gemini_sse = (
            b'data: {"candidates":[{"content":{"parts":[{"text":"hi"}]}}]}\n\n'
            b'data: {"candidates":[{"content":{"parts":[]},"finishReason":"STOP"}]}\n\n'
        )
        upstream = FakeUpstream(content_type="text/event-stream", body=gemini_sse)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("g1", base_url, provider="gemini", keys=("gem-key",))
            catalog = Catalog(channels=(channel,), units=(make_unit("g1", alias="alias", upstream_model="gemini-real"),))
            forwarder = Forwarder(lambda: catalog)
            result = await forwarder.forward(
                method="POST",
                protocol=Protocol.CHAT,
                body=chat_body("alias", stream=True),
            )
            assert result.status == 200 and result.content_type == "text/event-stream"
            seen = upstream.requests[0]
            assert seen.path == "/v1beta/models/gemini-real:streamGenerateContent"
            assert seen.query == "alt=sse"
            assert seen.headers["x-goog-api-key"] == "gem-key"
            sent = json.loads(seen.body)
            assert sent["contents"] == [{"role": "user", "parts": [{"text": "hi"}]}]
            raw = await result.collect()
            assert b"data: [DONE]" in raw
            frames = sse_frames(raw)
            assert frames[0]["choices"][0]["delta"]["content"] == "hi"
            finish = [f for f in frames if f.get("choices") and f["choices"][0].get("finish_reason")]
            assert finish[0]["choices"][0]["finish_reason"] == "stop"
        finally:
            await server.close()

    run(scenario())


def test_forward_gemini_same_protocol_uses_path_model() -> None:
    """Gemini 同协议转发：模型名取自 URL 路径并替换成上游模型，请求体原样透传。"""

    async def scenario() -> None:
        answer = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "ok"}]}, "finishReason": "STOP"}]}
        ).encode()
        upstream = FakeUpstream(body=answer)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("g1", base_url, provider="google")
            catalog = Catalog(channels=(channel,), units=(make_unit("g1", alias="alias", upstream_model="gemini-real"),))
            forwarder = Forwarder(lambda: catalog)
            body = json.dumps({"contents": [{"role": "user", "parts": [{"text": "hi"}]}]}).encode()
            result = await forwarder.forward(
                method="POST",
                protocol=Protocol.GEMINI,
                body=body,
                model="alias",
                path="/v1beta/models/alias:generateContent",
            )
            assert result.status == 200
            assert upstream.requests[0].path == "/v1beta/models/gemini-real:generateContent"
            assert upstream.requests[0].query == ""
            assert upstream.requests[0].body == body
            assert json.loads(await result.collect())["candidates"][0]["content"]["parts"][0]["text"] == "ok"
        finally:
            await server.close()

    run(scenario())


def test_forward_gemini_stream_with_tool_call_transcodes_to_chat() -> None:
    """Gemini 流里同帧的 functionCall + STOP 转成 chat 的 tool_calls 帧与 finish_reason。"""

    async def scenario() -> None:
        gemini_sse = (
            b'data: {"candidates":[{"content":{"parts":[{"text":"let me look"}]}}]}\n\n'
            b'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"read","args":{"path":"a"}}}]},"finishReason":"STOP"}]}\n\n'
        )
        upstream = FakeUpstream(content_type="text/event-stream", body=gemini_sse)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("g1", base_url, provider="gemini")
            catalog = Catalog(channels=(channel,), units=(make_unit("g1", upstream_model="gemini-real"),))
            forwarder = Forwarder(lambda: catalog)
            result = await forwarder.forward(
                method="POST",
                protocol=Protocol.CHAT,
                body=chat_body("alias", stream=True),
            )
            raw = await result.collect()
            assert b"data: [DONE]" in raw
            frames = sse_frames(raw)
            assert frames[0]["choices"][0]["delta"]["content"] == "let me look"
            tool_frames = [
                f for f in frames if f.get("choices") and f["choices"][0].get("delta", {}).get("tool_calls")
            ]
            call = tool_frames[0]["choices"][0]["delta"]["tool_calls"][0]
            assert call["id"] == "gemini_call_read" and call["function"]["name"] == "read"
            assert json.loads(call["function"]["arguments"]) == {"path": "a"}
            finish = [f for f in frames if f.get("choices") and f["choices"][0].get("finish_reason")]
            assert finish[0]["choices"][0]["finish_reason"] == "tool_calls"
        finally:
            await server.close()

    run(scenario())


def test_forward_gemini_stream_inbound_to_chat_upstream() -> None:
    """Gemini 流式入站 → chat 上游：IR 的 stream 被置位，chat SSE 转回 Gemini SSE。"""

    async def scenario() -> None:
        chat_sse = (
            b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
            b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            b"data: [DONE]\n\n"
        )
        upstream = FakeUpstream(content_type="text/event-stream", body=chat_sse)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url, provider="openai")
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", alias="alias", upstream_model="real-model"),))
            forwarder = Forwarder(lambda: catalog)
            body = json.dumps({"contents": [{"role": "user", "parts": [{"text": "hi"}]}]}).encode()
            result = await forwarder.forward(
                method="POST",
                protocol=Protocol.GEMINI,
                body=body,
                model="alias",
                path="/v1beta/models/alias:streamGenerateContent",
            )
            assert result.status == 200 and result.content_type == "text/event-stream"
            seen = upstream.requests[0]
            assert seen.path == "/v1/chat/completions"
            sent = json.loads(seen.body)
            assert sent["model"] == "real-model" and sent["stream"] is True
            assert sent["messages"] == [{"role": "user", "content": "hi"}]
            frames = sse_frames(await result.collect())
            assert frames[0]["candidates"][0]["content"]["parts"][0] == {"text": "hi"}
            assert frames[-1]["candidates"][0]["finishReason"] == "STOP"
        finally:
            await server.close()

    run(scenario())


# ---- 健康与重试 ----

def test_forward_transcoded_stream_error_frame_is_not_a_fake_finish() -> None:
    """跨协议流式时上游错误帧不被伪装成正常结束：不补发 finish，chat 入站原样转出错误帧。"""

    async def scenario() -> None:
        upstream_sse = (
            b'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hi"}}\n\n'
            b'data: {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}\n\n'
        )
        upstream = FakeUpstream(content_type="text/event-stream", body=upstream_sse)
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url, provider="anthropic")
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", upstream_model="claude-real"),))
            forwarder = Forwarder(lambda: catalog)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body("alias", stream=True))
            raw = await result.collect()
            assert b"Overloaded" in raw
            assert b"data: [DONE]" not in raw
        finally:
            await server.close()

    run(scenario())


def test_forward_switches_candidate_on_upstream_error() -> None:
    """第一个候选 500：记 FATAL 并换下一候选成功，健康表能看出首个单元在冷却。"""

    async def scenario() -> None:
        bad = FakeUpstream(status=500, body=b'{"error":{"message":"boom"}}')
        good = FakeUpstream(body=b'{"ok":true}')
        bad_server, bad_url = await start_upstream(bad)
        good_server, good_url = await start_upstream(good)
        try:
            catalog = Catalog(
                channels=(make_channel("bad", bad_url), make_channel("good", good_url)),
                units=(make_unit("bad"), make_unit("good")),
            )
            health = HealthTable()
            forwarder = Forwarder(lambda: catalog, health=health)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            assert result.status == 200 and await result.collect() == b'{"ok":true}'
            assert len(bad.requests) == 1 and len(good.requests) == 1
            assert health.is_cooling("bad/0/alias")
            assert not health.is_cooling("good/0/alias")
            assert health.entry("good/0/alias").requests == 1
        finally:
            await bad_server.close()
            await good_server.close()

    run(scenario())


def test_forward_429_records_throttle_with_retry_after() -> None:
    """429：按 Retry-After 记 THROTTLED 冷却并换候选重试。"""

    async def scenario() -> None:
        limited = FakeUpstream(status=429, body=b'{"error":{"message":"slow"}}', headers={"Retry-After": "2"})
        good = FakeUpstream(body=b'{"ok":true}')
        limited_server, limited_url = await start_upstream(limited)
        good_server, good_url = await start_upstream(good)
        try:
            catalog = Catalog(
                channels=(make_channel("limited", limited_url), make_channel("good", good_url)),
                units=(make_unit("limited"), make_unit("good")),
            )
            health = HealthTable()
            forwarder = Forwarder(lambda: catalog, health=health)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            assert result.status == 200
            remaining = health.remaining_cooldown_ms("limited/0/alias")
            assert 1_000 < remaining <= 2_000
            assert len(good.requests) == 1
        finally:
            await limited_server.close()
            await good_server.close()

    run(scenario())


def test_forward_auth_failure_does_not_retry_or_penalize_health() -> None:
    """401/403：抛 AuthenticationFailed，不换候选，也不记健康失败。"""

    async def scenario() -> None:
        unauthorized = FakeUpstream(status=401, body=b'{"error":{"message":"bad key"}}')
        good = FakeUpstream(body=b'{"ok":true}')
        bad_server, bad_url = await start_upstream(unauthorized)
        good_server, good_url = await start_upstream(good)
        try:
            catalog = Catalog(
                channels=(make_channel("bad", bad_url), make_channel("good", good_url)),
                units=(make_unit("bad"), make_unit("good")),
            )
            health = HealthTable()
            forwarder = Forwarder(lambda: catalog, health=health)
            with pytest.raises(ModelCallError) as exc_info:
                await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            assert exc_info.value.kind == "AuthenticationFailed"
            assert len(unauthorized.requests) == 1 and len(good.requests) == 0
            assert health.entry("bad/0/alias").requests == 0
        finally:
            await bad_server.close()
            await good_server.close()

    run(scenario())


def test_forward_rejects_invalid_transcoded_request_body() -> None:
    """跨协议转码前入站请求体解码失败 → 抛 InvalidRequest，不访问上游。"""

    async def scenario() -> None:
        upstream = FakeUpstream(body=b"{}")
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url, provider="openai")
            catalog = Catalog(channels=(channel,), units=(make_unit("c1"),))
            forwarder = Forwarder(lambda: catalog)
            body = json.dumps({"model": "alias", "messages": "not-a-list"}).encode()
            with pytest.raises(InvalidRequest):
                await forwarder.forward(method="POST", protocol=Protocol.MESSAGES, body=body)
            assert len(upstream.requests) == 0
        finally:
            await server.close()

    run(scenario())


def test_forward_unknown_model_and_all_unavailable() -> None:
    """未知模型抛 ModelNotFound；候选全部冷却时抛 AllCandidatesUnavailable 并带剩余冷却。"""

    async def scenario() -> None:
        upstream = FakeUpstream(body=b"{}")
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url)
            catalog = Catalog(channels=(channel,), units=(make_unit("c1"),))
            health = HealthTable()
            forwarder = Forwarder(lambda: catalog, health=health)
            with pytest.raises(ModelNotFound) as missing:
                await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body("missing"))
            assert missing.value.model == "missing"
            health.record("c1/0/alias", AttemptReport(AttemptOutcome.FATAL))
            with pytest.raises(AllCandidatesUnavailable) as unavailable:
                await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body("alias"))
            assert unavailable.value.retry_after_ms > 0
            assert len(upstream.requests) == 0
        finally:
            await server.close()

    run(scenario())


def test_forward_uses_fallback_channel_after_primary_failure() -> None:
    """普通渠道 500 被排除后，换候选时使用 fallback 渠道。"""

    async def scenario() -> None:
        primary = FakeUpstream(status=500, body=b"{}")
        backup = FakeUpstream(body=b'{"backup":true}')
        primary_server, primary_url = await start_upstream(primary)
        backup_server, backup_url = await start_upstream(backup)
        try:
            catalog = Catalog(
                channels=(make_channel("primary", primary_url), make_channel("backup", backup_url, fallback=True)),
                units=(make_unit("primary"), make_unit("backup")),
            )
            forwarder = Forwarder(lambda: catalog)
            result = await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            assert result.status == 200 and await result.collect() == b'{"backup":true}'
            assert len(primary.requests) == 1 and len(backup.requests) == 1
        finally:
            await primary_server.close()
            await backup_server.close()

    run(scenario())


def test_forward_connection_failure_and_timeout_are_typed() -> None:
    """连接失败 → ReadFailed；首字节超时 → Timeout；都会记 FATAL。"""

    async def scenario() -> None:
        slow = FakeUpstream(body=b"{}", delay=0.3)
        slow_server, slow_url = await start_upstream(slow)
        dead_server, dead_url = await start_upstream(FakeUpstream(body=b"{}"))
        await dead_server.close()
        try:
            catalog = Catalog(channels=(make_channel("dead", dead_url),), units=(make_unit("dead"),))
            health = HealthTable()
            forwarder = Forwarder(lambda: catalog, health=health)
            with pytest.raises(ModelCallError) as refused:
                await forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            assert refused.value.kind == "ReadFailed"
            assert health.is_cooling("dead/0/alias")

            timeout_catalog = Catalog(
                channels=(make_channel("slow", slow_url),),
                units=(make_unit("slow"),),
            )
            timeout_health = HealthTable()
            timeout = aiohttp.ClientTimeout(total=None, sock_connect=0.05, sock_read=0.05)
            timeout_forwarder = Forwarder(lambda: timeout_catalog, health=timeout_health, timeout=timeout)
            with pytest.raises(ModelCallError) as timed_out:
                await timeout_forwarder.forward(method="POST", protocol=Protocol.CHAT, body=chat_body())
            assert timed_out.value.kind == "Timeout"
            assert timeout_health.is_cooling("slow/0/alias")
        finally:
            await slow_server.close()

    run(scenario())


def test_forward_passthrough_keeps_path_and_query() -> None:
    """PASSTHROUGH：保留入站路径与查询串，请求体原样转发。"""

    async def scenario() -> None:
        upstream = FakeUpstream(body=b'{"data":[]}')
        server, base_url = await start_upstream(upstream)
        try:
            channel = make_channel("c1", base_url, provider="openai")
            catalog = Catalog(channels=(channel,), units=(make_unit("c1", upstream_model="alias"),))
            forwarder = Forwarder(lambda: catalog)
            body = b'{"model":"alias","input":"hi"}'
            result = await forwarder.forward(
                method="POST",
                protocol=Protocol.PASSTHROUGH,
                body=body,
                model="alias",
                path="/v1/embeddings",
                query="x=1",
            )
            assert result.status == 200
            seen = upstream.requests[0]
            assert seen.path == "/v1/embeddings" and seen.query == "x=1" and seen.body == body
            assert seen.headers["authorization"] == "Bearer sk-1"
        finally:
            await server.close()

    run(scenario())


# ---- ForwarderBackend（Harness 的同步 ModelBackend 适配） ----


class ThreadedUpstream:
    """在独立线程的事件循环里运行假上游，供同步调用路径测试。"""

    def __init__(self, upstream: FakeUpstream) -> None:
        self.upstream = upstream
        self.loop = asyncio.new_event_loop()
        self.base_url = ""
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop: asyncio.Event | None = None

    def start(self) -> str:
        """启动上游并返回 base_url。"""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)
        return self.base_url

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._serve())
        self.loop.close()

    async def _serve(self) -> None:
        runner = web.AppRunner(self.upstream.app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
        self.base_url = f"http://127.0.0.1:{port}"
        self._stop = asyncio.Event()
        self._ready.set()
        await self._stop.wait()
        await runner.cleanup()

    def stop(self) -> None:
        """停掉上游线程。"""
        if self._stop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(self._stop.set)
        if self._thread is not None:
            self._thread.join(timeout=5)


def test_forwarder_backend_feeds_openai_model() -> None:
    """ForwarderBackend 把 OpenAiModel 编码的 chat 请求同步转发到上游并解析 SSE。"""
    sse = (
        b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
        b"data: [DONE]\n\n"
    )
    upstream = FakeUpstream(content_type="text/event-stream", body=sse)
    threaded = ThreadedUpstream(upstream)
    base_url = threaded.start()
    try:
        channel = make_channel("c1", base_url, keys=("sk-1",))
        catalog = Catalog(channels=(channel,), units=(make_unit("c1", alias="alias", upstream_model="real-model"),))
        forwarder = Forwarder(lambda: catalog)
        model = OpenAiModel(OpenAiConfig(model="alias", backend=ForwarderBackend(forwarder)))
        response = model.request(Request(history=[Record(1, None, 1, Input("hi"))]))
        assert response.text == "hello"
        seen = upstream.requests[0]
        assert seen.path == "/v1/chat/completions"
        sent = json.loads(seen.body)
        assert sent["model"] == "real-model" and sent["stream"] is True
    finally:
        threaded.stop()


def test_forwarder_backend_maps_unknown_model_to_failed() -> None:
    """ForwarderBackend 把 ModelNotFound 映射成非瞬态的 ModelCallError(Failed)。"""
    catalog: Catalog = Catalog()
    forwarder = Forwarder(lambda: catalog)
    backend = ForwarderBackend(forwarder)
    with pytest.raises(ModelCallError) as exc_info:
        backend.complete(chat_body("missing"))
    assert exc_info.value.kind == "Failed"


def test_reasoning_effort_fallback_helpers() -> None:
    """去掉 reasoning_effort 的辅助函数：无字段/非 JSON 返回 None；拒绝识别只认 400/422 且点名 reasoning_effort。"""
    body = b'{"model":"m","reasoning_effort":"max","messages":[]}'
    stripped = without_reasoning_effort(body)
    assert stripped is not None and "reasoning_effort" not in json.loads(stripped)
    assert without_reasoning_effort(b'{"model":"m"}') is None
    assert without_reasoning_effort(b"not json") is None
    assert is_reasoning_effort_rejection(ModelCallError("Failed", "upstream HTTP 400: unsupported reasoning_effort 'max'"))
    assert is_reasoning_effort_rejection(ModelCallError("Failed", "upstream HTTP 422: invalid reasoning effort"))
    assert not is_reasoning_effort_rejection(ModelCallError("Failed", "upstream HTTP 500: reasoning"))
    assert not is_reasoning_effort_rejection(ModelCallError("Failed", "upstream HTTP 400: unknown model"))
    assert not is_reasoning_effort_rejection(ModelCallError("UpstreamUnavailable", "upstream HTTP 400: reasoning_effort"))


def test_forwarder_backend_retries_without_reasoning_effort_when_rejected() -> None:
    """上游 400 拒绝 reasoning_effort 时，ForwarderBackend 去掉该字段重试一次并成功。"""
    sse = (
        b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
        b"data: [DONE]\n\n"
    )
    upstream = FakeUpstream(
        queued=[
            (
                400,
                "application/json",
                b'{"error":{"message":"Please fix the api request format. Error due to unsupported reasoning_effort \'max\' for this model"}}',
            ),
            (200, "text/event-stream", sse),
        ]
    )
    threaded = ThreadedUpstream(upstream)
    base_url = threaded.start()
    try:
        channel = make_channel("c1", base_url, keys=("sk-1",))
        catalog = Catalog(channels=(channel,), units=(make_unit("c1", alias="alias", upstream_model="real-model"),))
        forwarder = Forwarder(lambda: catalog)
        model = OpenAiModel(OpenAiConfig(model="alias", backend=ForwarderBackend(forwarder)))
        response = model.request(
            Request(
                history=[Record(1, None, 1, Input("hi"))],
                request_config=RequestConfig(model="alias", thinking=Thinking.MAX),
            )
        )
        assert response.text == "hello"
        assert len(upstream.requests) == 2
        first = json.loads(upstream.requests[0].body)
        second = json.loads(upstream.requests[1].body)
        assert first["reasoning_effort"] == "max"
        assert "reasoning_effort" not in second
        assert second["messages"] == first["messages"] and second["model"] == "real-model"
    finally:
        threaded.stop()


def test_forwarder_backend_does_not_retry_unrelated_400() -> None:
    """上游 400 与 reasoning 无关时，ForwarderBackend 不重试。"""
    upstream = FakeUpstream(queued=[(400, "application/json", b'{"error":{"message":"bad model"}}')])
    threaded = ThreadedUpstream(upstream)
    base_url = threaded.start()
    try:
        channel = make_channel("c1", base_url, keys=("sk-1",))
        catalog = Catalog(channels=(channel,), units=(make_unit("c1", alias="alias", upstream_model="real-model"),))
        forwarder = Forwarder(lambda: catalog)
        model = OpenAiModel(OpenAiConfig(model="alias", backend=ForwarderBackend(forwarder)))
        with pytest.raises(ModelCallError) as exc_info:
            model.request(
                Request(
                    history=[Record(1, None, 1, Input("hi"))],
                    request_config=RequestConfig(model="alias", thinking=Thinking.MAX),
                )
            )
        assert exc_info.value.kind == "Failed"
        assert len(upstream.requests) == 1
    finally:
        threaded.stop()
