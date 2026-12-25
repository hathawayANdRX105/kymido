"""上游渠道 HTTP 探测与模型列表拉取（仅管理面自用，不涉及数据面转发）。"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from g1_model_request.protocol.ir import Protocol
from g1_model_request.protocol.registry import protocol_for_channel_type
from g1_model_request.upstream import (
    append_auth_and_custom_headers,
    build_models_url,
    build_probe_url,
    headers_from_settings,
)

DEFAULT_TIMEOUT_SECONDS = 15.0
# 测活默认提示词：预设（channels.probe_prompt）可为每次探测指定更具体的 prompt。
DEFAULT_PROBE_PROMPT = "hi"
# 测活请求的输出上限：要能装下测试 prompt 的完整回复（不是只发一个 token 的 liveness）。
PROBE_MAX_TOKENS = 512
# 回复文本上限：面板展示用，超出截断。
REPLY_LIMIT = 4000


@dataclass(frozen=True, slots=True)
class FetchResult:
    """拉取模型列表的结果：models 为空且 http_status 非空表示上游返回了非 2xx。"""

    models: tuple[str, ...]
    http_status: int | None = None


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """一次探活的结果：ok 为 2xx，否则记录状态码、耗时与截断后的错误体；reply 为模型回复。"""

    ok: bool
    status_code: int
    latency_ms: int
    error_msg: str
    model: str
    reply: str = ""


def _http(method: str, url: str, headers: dict[str, str], payload: bytes | None, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:  # noqa: BLE001
            body = b""
        return exc.code, body


def parse_models_response(proto: Protocol, body: bytes) -> list[str]:
    """解析 /models 响应：OpenAI 取 data[].id，Gemini 取 models[].name 并去掉 models/ 前缀。"""
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise ValueError("invalid upstream models response") from exc
    if not isinstance(parsed, dict):
        raise ValueError("invalid upstream models response")
    obj = parsed
    if proto is Protocol.GEMINI:
        names = [str(item["name"]).removeprefix("models/") for item in _as_dict_items(obj.get("models")) if isinstance(item.get("name"), str)]
        return [name for name in names if name]
    items = obj.get("data") if "data" in obj else obj.get("models")
    return [candidate for candidate in (_model_id(item) for item in _as_dict_items(items)) if candidate]


def _as_dict_items(value: object) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _model_id(item: Any) -> str:
    match item:
        case str() as text:
            return text
        case dict():
            value = item.get("id", item.get("name"))
            return value if isinstance(value, str) else ""
        case _:
            return ""


def fetch_models(
    channel_type: str,
    base_url: str,
    api_key: str,
    custom_headers: list[tuple[str, str]],
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> FetchResult:
    """GET /models 拉取上游模型列表；非 2xx 返回空列表加 http_status。"""
    proto = protocol_for_channel_type(channel_type)
    url = build_models_url(base_url, proto)
    headers = append_auth_and_custom_headers(proto, api_key, custom_headers, include_content_type=False)
    status, body = _http("GET", url, headers, None, timeout)
    if not 200 <= status < 300:
        return FetchResult((), status)
    return FetchResult(tuple(parse_models_response(proto, body)))


def build_probe_payload(
    proto: Protocol,
    model: str,
    prompt: str = DEFAULT_PROBE_PROMPT,
    max_tokens: int = PROBE_MAX_TOKENS,
) -> bytes:
    """构造测活请求体（默认最多 512 个输出 token），形状按协议族区分；prompt 为空回落默认。"""
    text = prompt or DEFAULT_PROBE_PROMPT
    match proto:
        case Protocol.GEMINI:
            payload: dict[str, Any] = {"contents": [{"parts": [{"text": text}]}], "generationConfig": {"maxOutputTokens": max_tokens}}
        case Protocol.RESPONSES:
            payload = {"model": model, "input": text, "max_output_tokens": max_tokens}
        case _:
            payload = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": text}]}
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _join_texts(items: object) -> str:
    """把 text / {text} / {content:[...]} 形态的片段拼成一段文本。"""
    if isinstance(items, str):
        return items
    if not isinstance(items, list):
        return ""
    parts: list[str] = []
    for item in items:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, dict):
            text = item.get("text")
            if isinstance(text, str):
                parts.append(text)
                continue
            nested = item.get("content")
            if nested is not None:
                parts.append(_join_texts(nested))
    return "".join(parts)


def extract_reply(proto: Protocol, body: bytes) -> str:
    """从测活响应体里取模型回复文本（按协议族）；非 JSON 或取不到返回空串。"""
    try:
        root = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return ""
    if not isinstance(root, dict):
        return ""
    match proto:
        case Protocol.MESSAGES:
            reply = _join_texts(root.get("content"))
        case Protocol.GEMINI:
            candidates = root.get("candidates")
            first = candidates[0] if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict) else None
            content = first.get("content") if first is not None else None
            reply = _join_texts(content.get("parts")) if isinstance(content, dict) else ""
        case Protocol.RESPONSES:
            output_text = root.get("output_text")
            reply = output_text if isinstance(output_text, str) and output_text else _join_texts(root.get("output"))
        case _:
            choices = root.get("choices")
            choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
            message = choice.get("message") if choice is not None else None
            reply = _join_texts(message.get("content")) if isinstance(message, dict) else ""
    return reply[:REPLY_LIMIT]


def _sanitize_snippet(body: bytes) -> str:
    """把上游错误体截到 240 字节并只保留可打印 ASCII。"""
    snippet = body[:240]
    text = "".join(chr(b) for b in snippet if 0x20 <= b < 0x7F)
    return text + ("..." if len(body) > len(snippet) else "")


def probe_channel(
    channel_type: str,
    base_url: str,
    api_key: str,
    model: str,
    custom_headers: list[tuple[str, str]],
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    prompt: str = DEFAULT_PROBE_PROMPT,
) -> ProbeResult:
    """向上游发一次最小 LLM 请求；2xx 视为 ok，其余记 HTTP 状态与截断的错误体。"""
    start_ms = int(time.monotonic() * 1000)
    proto = protocol_for_channel_type(channel_type)
    try:
        url = build_probe_url(base_url, proto, model)
        headers = append_auth_and_custom_headers(proto, api_key, custom_headers, include_content_type=True)
        payload = build_probe_payload(proto, model, prompt)
    except Exception as exc:  # noqa: BLE001
        return ProbeResult(False, 0, 0, exc.__class__.__name__, model)
    try:
        status, body = _http("POST", url, headers, payload, timeout)
    except Exception as exc:  # noqa: BLE001 - 网络错误统一为失败结果
        return ProbeResult(False, 0, max(0, int(time.monotonic() * 1000) - start_ms), exc.__class__.__name__, model)
    latency = max(0, int(time.monotonic() * 1000) - start_ms)
    if 200 <= status < 300:
        return ProbeResult(True, status, latency, "", model, extract_reply(proto, body))
    return ProbeResult(False, status, latency, f"HTTP {status}: {_sanitize_snippet(body)}", model)
