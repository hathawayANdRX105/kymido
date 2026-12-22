"""协议转发核心：入站请求 → 选路 → 上游调用 → 响应（同协议透传 / 跨协议转码）。

只做四种路由策略 + 协议转发；不做鉴权闸、配额、计量计费、缓存、粘性、限流与代理池。

请求链路：
1. `Forwarder.forward`：从请求体（或 URL 路径）取 model，调 `catalog_provider` 取得当前目录
   （`g2_model.catalog.load_catalog`，每次请求重读、不缓存），用 `routing.select_route` 选出一个
   路由单元（层策略 `legacy`/`priority`/`context`，同层选择器 `p2c`/`weighted_random`/
   `round_robin`/`sequential`，普通渠道优先，必要时 fallback 渠道）。
2. `_attempt`：按上游协议（`protocol_for_channel_type(channel.provider_type)`）拼 URL 与认证头
   （`upstream.py`），处理请求体：
   - 同协议：原始字节透传，仅当别名与上游模型不同时改写 JSON 的 `model` 字段；
   - 跨协议：`src.decode_request → IR → dst.encode_request`（`ir.model = upstream_model`）；
   - `PASSTHROUGH`：保留入站路径与查询串，请求体原样。
3. 响应：
   - 同协议：透传上游状态码、`Content-Type` 与字节流（流式逐块）；
   - 跨协议非流式：`dst.decode_response → IR → src.encode_response`；
   - 跨协议流式（上游 `text/event-stream`）：逐行 `decode_stream_line → StreamEncoder.encode`，
     结束时调 `encoder.finish()`。
4. 健康上报（`HealthTable`）：2xx 记 `SUCCESS`（带延迟）；429 记 `THROTTLED` 并按 `Retry-After`
   设置冷却；408/5xx/超时/连接失败记 `FATAL`；401/403 不记健康。
5. 失败分类与重试：
   - 401/403 → `ModelCallError("AuthenticationFailed")`，不重试；
   - 429/408/5xx → `ModelCallError("UpstreamUnavailable")`，排除该单元后换候选（默认最多 3 次）；
   - 超时 → `Timeout`；连接/读失败 → `ReadFailed`；其他 4xx → `Failed`（不重试）；
   - 全部候选冷却中 → `AllCandidatesUnavailable(retry_after_ms)`；目录无候选 → `ModelNotFound`。
6. `ForwarderBackend`：把 `OpenAiModel` 编码的 chat 请求（同步 `complete(body)`）接到同一个
   `Forwarder`，供 Harness 的 `ModelFactory` 使用；上游 400 拒绝 `reasoning_effort` 时去掉该字段重试一次。
7. 用量日志：每次上游尝试（成功或失败）都通过 `on_usage` 回调报告 `UsageRecord`
   （模型、渠道、token、耗时、首块延迟、状态码）；token 从非流式响应或 SSE 流的 usage 事件里
   解析（chat 流式请求自动注入 `stream_options.include_usage`）；装配层把它写入 `usage_logs`。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, replace
from email.utils import parsedate_to_datetime
from typing import Any

import aiohttp

from g0_core.catalog_types import BASELINE_GROUP, Catalog, ChannelRecord
from g0_core.harness_types.model_contract import CallErrorName, ModelCallError

from .backend import BackendResponse
from .protocol.ir import Protocol, UsageIR
from .protocol.frames import sse_data
from .protocol.registry import codec_for, protocol_for_channel_type
from .routing import (
    AllUnavailable,
    AttemptOutcome,
    AttemptReport,
    HealthTable,
    ModelUnknown,
    RoundRobinTable,
    RouteRequest,
    SelectedRoute,
    select_route,
)
from .upstream import (
    append_auth_and_custom_headers,
    build_passthrough_url,
    build_request_url,
    headers_from_settings,
)

CONNECT_TIMEOUT_SECONDS = 30.0
# 读超时是「两次收到字节之间」的上限，不是整个请求的时限：非流式补全在生成完成前
# 不发送任何字节，max 思考档的推理模型可能远超 30 秒，所以给足 5 分钟。
READ_TIMEOUT_SECONDS = 300.0
DEFAULT_MAX_ATTEMPTS = 3
ERROR_BODY_LIMIT = 512

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class UsageRecord:
    """一次上游请求的用量摘要，由装配层写入 `usage_logs`。"""

    model: str
    channel_key: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0
    is_stream: bool = False
    status_code: int = 0
    duration_ms: int = 0
    first_token_ms: int = 0


UsageCallback = Callable[[UsageRecord], None]


class ModelNotFound(Exception):
    """目录里没有该模型的任何候选路由。"""

    def __init__(self, model: str) -> None:
        super().__init__(f"no candidate for model: {model}")
        self.model = model


class AllCandidatesUnavailable(Exception):
    """有候选但全部在冷却中；`retry_after_ms` 后可能恢复。"""

    def __init__(self, retry_after_ms: int) -> None:
        super().__init__("all candidates unavailable")
        self.retry_after_ms = retry_after_ms


class InvalidRequest(Exception):
    """入站请求体无法按入站协议解码（跨协议转码前失败）。"""


@dataclass(slots=True)
class ForwardResult:
    """一次转发的结果：上游状态码、内容类型与响应体分片迭代器。"""

    status: int
    content_type: str
    chunks: AsyncIterator[bytes]

    async def collect(self) -> bytes:
        """把响应体分片读完并拼成完整字节串。"""
        pieces: list[bytes] = []
        async for chunk in self.chunks:
            pieces.append(chunk)
        return b"".join(pieces)

    async def close(self) -> None:
        """提前关闭响应体迭代器（释放上游连接）。"""
        close = getattr(self.chunks, "aclose", None)
        if close is not None:
            await close()


# ---- 请求体与路径解析 ----


def extract_model(body: bytes) -> str | None:
    """从请求体里取 model 字段；缺失或非字符串返回 None。"""
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    model = parsed.get("model")
    if isinstance(model, str) and model:
        return model
    return None


def extract_model_from_path(path: str) -> str | None:
    """从 Gemini 路径 `/v1beta/models/{model}:generateContent` 里取模型名。"""
    marker = "/models/"
    at = path.find(marker)
    if at < 0:
        return None
    rest = path[at + len(marker) :]
    model = rest.split(":", 1)[0].strip("/")
    return model or None


def wants_stream(protocol: Protocol, body: bytes, path: str = "") -> bool:
    """是否请求流式响应：Gemini 看 URL 后缀，其余协议看 JSON 的 stream 字段。"""
    if protocol is Protocol.GEMINI:
        return ":streamGenerateContent" in path
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return False
    if not isinstance(parsed, dict):
        return False
    return bool(parsed.get("stream"))


def parse_retry_after_ms(raw: str | None, now_ms: int | None = None) -> int | None:
    """解析 Retry-After（秒数或 HTTP-date）为毫秒；缺失或非法返回 None。"""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text) * 1000
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    now = int(time.time() * 1000) if now_ms is None else now_ms
    delta = int(when.timestamp() * 1000) - now
    return delta if delta > 0 else None


# ---- 请求体改写 ----


def rewrite_model(body: bytes, upstream_model: str, *, include_stream_usage: bool = False) -> bytes:
    """同协议转发时改写请求体：model 字段与流式 usage 选项；没有变化时返回原字节。

    `include_stream_usage` 为真时，对流式 chat 请求补上 `stream_options.include_usage`
    （客户端已显式提供时不动），让上游在流末尾返回 usage。
    """
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return body
    if not isinstance(parsed, dict):
        return body
    changed = False
    if upstream_model and "model" in parsed and parsed.get("model") != upstream_model:
        parsed["model"] = upstream_model
        changed = True
    if include_stream_usage and parsed.get("stream") is True and "stream_options" not in parsed:
        parsed["stream_options"] = {"include_usage": True}
        changed = True
    if not changed:
        return body
    return json.dumps(parsed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def encode_upstream_body(
    direction: tuple[Protocol, Protocol],
    body: bytes,
    upstream_model: str,
    *,
    stream: bool = False,
) -> bytes:
    """把入站请求体变成上游协议：同协议只改 model，跨协议走两跳 IR，passthrough 原样。

    Gemini 的流式标志在 URL 路径里而不在请求体里，跨协议时由 `stream` 补回 IR；
    同协议 chat 流式请求补上 `stream_options.include_usage` 以拿到 usage。
    """
    src, dst = direction
    if src is Protocol.PASSTHROUGH or dst is Protocol.PASSTHROUGH:
        return body
    if src is dst:
        return rewrite_model(body, upstream_model, include_stream_usage=src is Protocol.CHAT and stream)
    ir = codec_for(src).decode_request(body)
    return codec_for(dst).encode_request(replace(ir, model=upstream_model, stream=ir.stream or stream))


# ---- 上游调用 ----


def encode_upstream_body_safe(
    direction: tuple[Protocol, Protocol],
    body: bytes,
    upstream_model: str,
    stream: bool,
) -> bytes:
    """同 encode_upstream_body，但把入站协议解码失败转成 InvalidRequest。"""
    try:
        return encode_upstream_body(direction, body, upstream_model, stream=stream)
    except ValueError as exc:
        raise InvalidRequest(f"invalid request body: {exc}") from exc


def _upstream_url(
    channel: ChannelRecord,
    route: SelectedRoute,
    protocol: Protocol,
    upstream_protocol: Protocol,
    stream: bool,
    path: str,
    query: str,
) -> str:
    """按入站/上游协议选择上游 URL。"""
    if protocol is Protocol.PASSTHROUGH or upstream_protocol is Protocol.PASSTHROUGH:
        return build_passthrough_url(channel.base_url, path, query)
    return build_request_url(channel.base_url, upstream_protocol, route.upstream_model, stream=stream)


def _status_report(status: int) -> tuple[CallErrorName, AttemptOutcome | None]:
    """上游 HTTP 状态 → (ModelCallError kind, 健康上报结果)。"""
    if status in (401, 403):
        return "AuthenticationFailed", None
    if status == 429:
        return "UpstreamUnavailable", AttemptOutcome.THROTTLED
    if status == 408 or status >= 500:
        return "UpstreamUnavailable", AttemptOutcome.FATAL
    return "Failed", None


def _body_snippet(body: bytes) -> str:
    """错误体预览：截到固定长度并只保留可打印字符。"""
    snippet = body[:ERROR_BODY_LIMIT]
    text = "".join(chr(b) for b in snippet if 0x20 <= b < 0x7F)
    return text + ("..." if len(body) > len(snippet) else "")


class Forwarder:
    """协议转发器：每次请求重新读取目录，共享健康表与轮询游标，不持有连接池。"""

    def __init__(
        self,
        catalog_provider: Callable[[], Catalog],
        *,
        health: HealthTable | None = None,
        round_robin: RoundRobinTable | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        timeout: aiohttp.ClientTimeout | None = None,
        on_usage: UsageCallback | None = None,
    ) -> None:
        self._catalog_provider = catalog_provider
        self.health = health if health is not None else HealthTable()
        self.round_robin = round_robin if round_robin is not None else RoundRobinTable()
        self._max_attempts = max(1, max_attempts)
        self._on_usage = on_usage
        self._timeout = timeout if timeout is not None else aiohttp.ClientTimeout(
            total=None,
            sock_connect=CONNECT_TIMEOUT_SECONDS,
            sock_read=READ_TIMEOUT_SECONDS,
        )

    async def forward(
        self,
        *,
        method: str,
        protocol: Protocol,
        body: bytes,
        model: str | None = None,
        path: str = "",
        query: str = "",
    ) -> ForwardResult:
        """选路并转发一次请求；失败时按可重试性换候选，最多尝试 max_attempts 次。"""
        resolved_model = model if model is not None else extract_model(body)
        if not resolved_model:
            raise ModelCallError("Failed", "model required")
        catalog = self._catalog_provider()
        excluded: set[str] = set()
        last_error: ModelCallError | None = None
        attempts = 0
        while attempts < self._max_attempts:
            selection = select_route(
                catalog.units,
                catalog.channels,
                RouteRequest(group=BASELINE_GROUP, model=resolved_model, exclude=frozenset(excluded)),
                self.health,
                round_robin=self.round_robin,
            )
            if isinstance(selection, ModelUnknown):
                if last_error is not None:
                    raise last_error
                raise ModelNotFound(resolved_model)
            if isinstance(selection, AllUnavailable):
                if last_error is not None:
                    raise last_error
                raise AllCandidatesUnavailable(selection.retry_after_ms)
            attempts += 1
            try:
                return await self._attempt(selection, method, protocol, body, path, query, resolved_model)
            except ModelCallError as exc:
                last_error = exc
                excluded.add(selection.unit.key)
                if not exc.is_transient():
                    raise
        assert last_error is not None
        raise last_error

    async def _attempt(
        self,
        route: SelectedRoute,
        method: str,
        protocol: Protocol,
        body: bytes,
        path: str,
        query: str,
        model: str,
    ) -> ForwardResult:
        """向选中的单元发起一次完整尝试：编码请求、调上游、处理状态与响应。"""
        channel = route.channel
        upstream_protocol = protocol_for_channel_type(channel.provider_type)
        stream = wants_stream(protocol, body, path)
        url = _upstream_url(channel, route, protocol, upstream_protocol, stream, path, query)
        headers = append_auth_and_custom_headers(
            upstream_protocol,
            route.key_secret,
            headers_from_settings(channel.settings),
            include_content_type=True,
        )
        upstream_body = encode_upstream_body_safe((protocol, upstream_protocol), body, route.upstream_model, stream)
        started_ms = int(time.monotonic() * 1000)
        session = aiohttp.ClientSession(timeout=self._timeout)
        try:
            response = await session.request(method, url, headers=headers, data=upstream_body)
        except TimeoutError as exc:
            await session.close()
            self._record(route, AttemptOutcome.FATAL, started_ms)
            self._report(route, model, 0, started_ms, stream)
            raise ModelCallError("Timeout", "upstream timed out") from exc
        except aiohttp.ClientError as exc:
            await session.close()
            self._record(route, AttemptOutcome.FATAL, started_ms)
            self._report(route, model, 0, started_ms, stream)
            raise ModelCallError("ReadFailed", str(exc)) from exc
        except BaseException:
            await session.close()
            raise
        status = response.status
        content_type = response.headers.get("Content-Type", "application/json")
        if status >= 400:
            try:
                error_body = await response.read()
            except (TimeoutError, aiohttp.ClientError):
                error_body = b""
            retry_after = parse_retry_after_ms(response.headers.get("Retry-After"))
            response.release()
            await session.close()
            kind, outcome = _status_report(status)
            if outcome is not None:
                self._record(route, outcome, started_ms, retry_after_ms=retry_after)
            self._report(route, model, status, started_ms, stream)
            detail = f"upstream HTTP {status}: {_body_snippet(error_body)}".rstrip(": ")
            raise ModelCallError(kind, detail)
        self._record(route, AttemptOutcome.SUCCESS, started_ms)
        same_protocol = (
            protocol is upstream_protocol or protocol is Protocol.PASSTHROUGH or upstream_protocol is Protocol.PASSTHROUGH
        )
        streamed = "text/event-stream" in content_type.lower()
        if not streamed:
            return await self._complete_whole(
                route, model, protocol, upstream_protocol, response, session, content_type, started_ms, stream, same_protocol
            )
        tracker = _AttemptUsage(codec_for(upstream_protocol))

        def on_done() -> None:
            self._report(
                route,
                model,
                status,
                started_ms,
                stream,
                usage=tracker.finish(),
                first_token_ms=tracker.first_token_ms,
            )

        if same_protocol:
            return ForwardResult(
                status=status,
                content_type=content_type,
                chunks=_raw_chunks(response, session, tracker, started_ms, on_done),
            )
        return ForwardResult(
            status=status,
            content_type="text/event-stream",
            chunks=_transcoded_chunks(response, session, upstream_protocol, protocol, tracker, started_ms, on_done),
        )

    async def _complete_whole(
        self,
        route: SelectedRoute,
        model: str,
        protocol: Protocol,
        upstream_protocol: Protocol,
        response: aiohttp.ClientResponse,
        session: aiohttp.ClientSession,
        content_type: str,
        started_ms: int,
        stream: bool,
        same_protocol: bool,
    ) -> ForwardResult:
        """非流式响应：完整读入上游响应，跨协议时转码，并报告用量。"""
        status = response.status
        try:
            raw = await response.read()
        except TimeoutError as exc:
            self._report(route, model, status, started_ms, stream)
            raise ModelCallError("Timeout", "upstream body timed out") from exc
        except aiohttp.ClientError as exc:
            self._report(route, model, status, started_ms, stream)
            raise ModelCallError("ReadFailed", str(exc)) from exc
        finally:
            response.release()
            await session.close()
        usage = _response_usage(upstream_protocol, raw)
        self._report(route, model, status, started_ms, stream, usage=usage)
        if same_protocol:
            return ForwardResult(status=status, content_type=content_type, chunks=_single_chunk(raw))
        try:
            ir = codec_for(upstream_protocol).decode_response(raw)
            encoded = codec_for(protocol).encode_response(ir)
        except ValueError as exc:
            raise ModelCallError("Failed", f"invalid upstream response: {exc}") from exc
        return ForwardResult(status=status, content_type="application/json", chunks=_single_chunk(encoded))

    def _report(
        self,
        route: SelectedRoute,
        model: str,
        status_code: int,
        started_ms: int,
        is_stream: bool,
        *,
        usage: UsageIR | None = None,
        first_token_ms: int = 0,
    ) -> None:
        """把一次上游尝试的用量摘要交给装配层（没提供回调时直接返回）。"""
        if self._on_usage is None:
            return
        prompt = usage.prompt_tokens if usage is not None else 0
        completion = usage.completion_tokens if usage is not None else 0
        cached = usage.cached_tokens if usage is not None else 0
        total = usage.total_tokens if usage is not None and usage.total_tokens > 0 else prompt + completion
        record = UsageRecord(
            model=model,
            channel_key=route.channel.key,
            prompt_tokens=prompt,
            completion_tokens=completion,
            cached_tokens=cached,
            total_tokens=total,
            is_stream=is_stream,
            status_code=status_code,
            duration_ms=max(0, int(time.monotonic() * 1000) - started_ms),
            first_token_ms=first_token_ms,
        )
        try:
            self._on_usage(record)
        except Exception:  # noqa: BLE001 - 用量日志失败不影响响应
            _LOGGER.warning("usage callback failed", exc_info=True)

    def _record(
        self,
        route: SelectedRoute,
        outcome: AttemptOutcome,
        started_ms: int,
        *,
        retry_after_ms: int | None = None,
    ) -> None:
        """把一次尝试结果记入健康表（延迟为本次尝试耗时）。"""
        latency_ms = max(0, int(time.monotonic() * 1000) - started_ms)
        self.health.record(route.unit.key, AttemptReport(outcome=outcome, latency_ms=latency_ms, retry_after_ms=retry_after_ms))


async def _single_chunk(data: bytes) -> AsyncIterator[bytes]:
    """把完整字节串包装成单分片迭代器。"""
    yield data


class _AttemptUsage:
    """收集一次上游尝试的 token 用量：逐行扫描上游 SSE，取出 codec 产出的 usage 事件。"""

    def __init__(self, codec: Any) -> None:
        self._codec = codec
        self._pending = b""
        self.usage: UsageIR | None = None
        self.first_token_ms = 0
        self._started = False

    def note_chunk(self, chunk: bytes, started_ms: int) -> None:
        """记录首块到达时间，并逐行扫描 usage。"""
        if not self._started:
            self._started = True
            self.first_token_ms = max(0, int(time.monotonic() * 1000) - started_ms)
        data = self._pending + chunk
        lines = data.split(b"\n")
        self._pending = lines.pop()
        for line in lines:
            self._scan(line)

    def _scan(self, line: bytes) -> None:
        try:
            decoded = self._codec.decode_stream_line(line)
        except Exception:  # noqa: BLE001 - 用量解析失败不影响转发
            return
        for event in decoded.events():
            if event.usage is not None:
                self.usage = event.usage

    def finish(self) -> UsageIR | None:
        """处理尾行并返回收集到的用量。"""
        if self._pending.strip():
            self._scan(self._pending)
        self._pending = b""
        return self.usage


def _response_usage(protocol: Protocol, raw: bytes) -> UsageIR | None:
    """从完整响应体里解析 token 用量；解析失败返回 None。"""
    try:
        return codec_for(protocol).decode_response(raw).usage
    except Exception:  # noqa: BLE001 - 用量解析失败不影响转发
        return None


async def _raw_chunks(
    response: aiohttp.ClientResponse,
    session: aiohttp.ClientSession,
    tracker: _AttemptUsage,
    started_ms: int,
    on_done: Callable[[], None],
) -> AsyncIterator[bytes]:
    """同协议透传：逐块读出上游响应体并扫描 usage，结束或中断时释放响应并关闭会话。"""
    try:
        async for chunk in response.content.iter_chunked(65536):
            if chunk:
                tracker.note_chunk(chunk, started_ms)
                yield chunk
    finally:
        response.release()
        await session.close()
        on_done()


def _stream_error_message(line: bytes) -> str | None:
    """一行 SSE 若是错误帧（`data: {"error": ...}`）返回其消息，否则 None。"""
    data = sse_data(line)
    if not data or data == "[DONE]":
        return None
    try:
        parsed = json.loads(data)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    error = parsed.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        return message if isinstance(message, str) and message else "upstream stream error"
    if isinstance(error, str) and error:
        return error
    return None


async def _transcoded_chunks(
    response: aiohttp.ClientResponse,
    session: aiohttp.ClientSession,
    upstream_protocol: Protocol,
    inbound_protocol: Protocol,
    tracker: _AttemptUsage,
    started_ms: int,
    on_done: Callable[[], None],
) -> AsyncIterator[bytes]:
    """跨协议流式：逐行解码上游 SSE 并扫描 usage，再编码成入站协议的 SSE。

    上游在 200 流里发错误帧时不伪造正常终态：错误帧原样转给 chat 入站（其
    Accumulator 会抛出带消息的 Failed），其余协议只记录日志，并且不再补发
    `encoder.finish()`，让客户端看到未完成的流而不是截断的「成功」回答。
    """
    decoder = codec_for(upstream_protocol)
    encoder = codec_for(inbound_protocol).new_stream_encoder()
    pending = b""
    finished = False
    failed = False
    try:
        async for chunk in response.content.iter_chunked(65536):
            tracker.note_chunk(chunk, started_ms)
            pending += chunk
            while b"\n" in pending and not finished:
                line, _, pending = pending.partition(b"\n")
                message = _stream_error_message(line)
                if message is not None:
                    _LOGGER.warning("upstream stream error: %s", message)
                    failed = True
                    finished = True
                    if inbound_protocol is Protocol.CHAT:
                        yield line + b"\n"
                    break
                decoded = decoder.decode_stream_line(line)
                for event in decoded.events():
                    encoded = encoder.encode(event)
                    if encoded:
                        yield encoded
                if decoded.done:
                    finished = True
            if finished:
                break
        if not finished and pending.strip():
            decoded = decoder.decode_stream_line(pending)
            for event in decoded.events():
                encoded = encoder.encode(event)
                if encoded:
                    yield encoded
            if decoded.done:
                finished = True
        if not failed:
            tail = encoder.finish()
            if tail:
                yield tail
    finally:
        response.release()
        await session.close()
        on_done()


# ---- Harness 模型后端适配 ----


def run_sync(coroutine: Any) -> Any:
    """在同步上下文里跑一个协程；当前线程已有运行中的事件循环时换线程执行。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coroutine).result()


class _BufferedResponse:
    """BackendResponse 的完整缓冲实现：body 已读全，iter_bytes 不再产出。"""

    def __init__(self, status: int, content_type: str, body: bytes) -> None:
        self.status = status
        self.content_type = content_type
        self.body = body

    def iter_bytes(self) -> tuple[bytes, ...]:
        """完整缓冲后不再有分片。"""
        return ()


def without_reasoning_effort(body: bytes) -> bytes | None:
    """去掉 chat 请求体顶层的 reasoning_effort；没有该字段或不是 JSON 对象时返回 None。"""
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return None
    if not isinstance(parsed, dict) or "reasoning_effort" not in parsed:
        return None
    parsed.pop("reasoning_effort")
    return json.dumps(parsed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def is_reasoning_effort_rejection(exc: ModelCallError) -> bool:
    """上游 400/422 且错误体点名 reasoning_effort：判定为不支持当前思考程度。"""
    if exc.kind != "Failed":
        return False
    detail = str(exc).lower()
    if "http 400" not in detail and "http 422" not in detail:
        return False
    return "reasoning_effort" in detail or "reasoning effort" in detail or "unsupported reasoning" in detail


class ForwarderBackend:
    """ModelBackend 适配：把 OpenAiModel 编码的 chat 请求交给 Forwarder 转发。"""

    def __init__(self, forwarder: Forwarder) -> None:
        self._forwarder = forwarder

    def complete(self, body: bytes) -> BackendResponse:
        """同步执行一次 chat 转发，把上游 SSE 完整读回成 BackendResponse。

        上游因不支持 `reasoning_effort` 返回 400 时，去掉该字段后重试一次。
        """
        model = extract_model(body)
        if not model:
            raise ModelCallError("Failed", "model required")
        try:
            return self._complete(body, model)
        except ModelCallError as exc:
            fallback = without_reasoning_effort(body) if is_reasoning_effort_rejection(exc) else None
            if fallback is None:
                raise
            return self._complete(fallback, model)

    def _complete(self, body: bytes, model: str) -> BackendResponse:
        """用给定请求体转发一次并缓冲成 BackendResponse。"""

        async def collect() -> tuple[int, str, bytes]:
            result = await self._forwarder.forward(method="POST", protocol=Protocol.CHAT, body=body, model=model)
            chunks: list[bytes] = []
            async for chunk in result.chunks:
                if chunk:
                    chunks.append(chunk)
            return result.status, result.content_type, b"".join(chunks)

        try:
            status, content_type, data = run_sync(collect())
        except ModelCallError:
            raise
        except ModelNotFound as exc:
            raise ModelCallError("Failed", str(exc)) from exc
        except AllCandidatesUnavailable as exc:
            raise ModelCallError("UpstreamUnavailable", f"all candidates unavailable (retry after {exc.retry_after_ms}ms)") from exc
        return _BufferedResponse(status, content_type, data)
