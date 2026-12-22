"""上游渠道 HTTP 探测与模型列表拉取（仅管理面自用，不涉及数据面转发）。"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

DEFAULT_TIMEOUT_SECONDS = 15.0


class ProtocolKind(StrEnum):
    """上游协议族：决定 URL 路径、认证头与请求体形状。"""

    OPENAI = "openai"
    OPENAI_RESPONSES = "openai_responses"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    PASSTHROUGH = "passthrough"


# 渠道类型别名 → 协议族。
_PROTOCOL_ALIASES: dict[str, ProtocolKind] = {
    "openai": ProtocolKind.OPENAI,
    "openai-responses": ProtocolKind.OPENAI_RESPONSES,
    "openai-resp": ProtocolKind.OPENAI_RESPONSES,
    "responses": ProtocolKind.OPENAI_RESPONSES,
    "anthropic": ProtocolKind.ANTHROPIC,
    "claude": ProtocolKind.ANTHROPIC,
    "gemini": ProtocolKind.GEMINI,
    "google": ProtocolKind.GEMINI,
}


def normalize_protocol(channel_type: str) -> ProtocolKind:
    """把渠道的 channel_type 归一化到协议族；空串按 openai，未知类型归为 passthrough。"""
    text = channel_type.strip().lower()
    if not text:
        return ProtocolKind.OPENAI
    return _PROTOCOL_ALIASES.get(text, ProtocolKind.PASSTHROUGH)


def _trim_base(base_url: str) -> str:
    return base_url.strip().rstrip("/")


def _with_v1(base: str, suffix: str) -> str:
    """在 base 上拼 /v1/<suffix>；base 已以 /v1 结尾时不重复拼。"""
    return f"{base}/{suffix}" if base.endswith("/v1") else f"{base}/v1/{suffix}"


def build_models_url(base_url: str, proto: ProtocolKind) -> str:
    """模型列表 URL：Gemini 走 /v1beta/models，其余走 /v1/models。"""
    base = _trim_base(base_url)
    match proto:
        case ProtocolKind.GEMINI:
            prefix = base if base.endswith(("/v1beta", "/v1")) else f"{base}/v1beta"
            return f"{prefix}/models"
        case _:
            return _with_v1(base, "models")


def build_probe_url(base_url: str, proto: ProtocolKind, model: str) -> str:
    """探活请求 URL：按协议族选 /chat/completions、/messages、:generateContent 或 /responses。"""
    base = _trim_base(base_url)
    match proto:
        case ProtocolKind.ANTHROPIC:
            return _with_v1(base, "messages")
        case ProtocolKind.GEMINI:
            prefix = base if base.endswith(("/v1beta", "/v1")) else f"{base}/v1beta"
            return f"{prefix}/models/{model}:generateContent"
        case ProtocolKind.OPENAI_RESPONSES:
            return _with_v1(base, "responses")
        case _:
            return _with_v1(base, "chat/completions")


def _as_dict(value: object) -> dict[str, Any]:
    match value:
        case dict() as obj:
            return obj
        case _:
            return {}


def headers_from_settings(settings: Any) -> list[tuple[str, str]]:
    """settings.headers 里的字符串键值对作为自定义请求头。"""
    headers = _as_dict(_as_dict(settings).get("headers"))
    return [(str(name), value) for name, value in headers.items() if isinstance(value, str)]


def _custom_headers_override_auth(custom: list[tuple[str, str]], proto: ProtocolKind) -> bool:
    auth_name = "x-goog-api-key" if proto is ProtocolKind.GEMINI else "x-api-key" if proto is ProtocolKind.ANTHROPIC else "authorization"
    return any(name.lower() == auth_name for name, _ in custom)


def append_auth_and_custom_headers(
    proto: ProtocolKind,
    api_key: str,
    custom: list[tuple[str, str]],
    *,
    include_content_type: bool,
) -> dict[str, str]:
    """组装请求头：默认认证头按协议派生，自定义头里已有认证头时以自定义为准。"""
    headers: dict[str, str] = {}
    if include_content_type:
        headers["content-type"] = "application/json"
    if api_key and not _custom_headers_override_auth(custom, proto):
        match proto:
            case ProtocolKind.ANTHROPIC:
                headers["x-api-key"] = api_key
                headers["anthropic-version"] = "2023-06-01"
            case ProtocolKind.GEMINI:
                headers["x-goog-api-key"] = api_key
            case _:
                headers["authorization"] = f"Bearer {api_key}"
    for name, value in custom:
        if name:
            headers[name] = value
    return headers


@dataclass(frozen=True, slots=True)
class FetchResult:
    """拉取模型列表的结果：models 为空且 http_status 非空表示上游返回了非 2xx。"""

    models: tuple[str, ...]
    http_status: int | None = None


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """一次探活的结果：ok 为 2xx，否则记录状态码、耗时与截断后的错误体。"""

    ok: bool
    status_code: int
    latency_ms: int
    error_msg: str
    model: str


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


def parse_models_response(proto: ProtocolKind, body: bytes) -> list[str]:
    """解析 /models 响应：OpenAI 取 data[].id，Gemini 取 models[].name 并去掉 models/ 前缀。"""
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise ValueError("invalid upstream models response") from exc
    match parsed:
        case dict() as obj:
            pass
        case _:
            raise ValueError("invalid upstream models response")
    if proto is ProtocolKind.GEMINI:
        names = [str(item["name"]).removeprefix("models/") for item in _as_dict_items(obj.get("models")) if isinstance(item.get("name"), str)]
        return [name for name in names if name]
    items = obj.get("data") if "data" in obj else obj.get("models")
    return [candidate for candidate in (_model_id(item) for item in _as_dict_items(items)) if candidate]


def _as_dict_items(value: object) -> list[dict[str, Any]]:
    match value:
        case list() as items:
            return [item for item in items if isinstance(item, dict)]
        case _:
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
    proto = normalize_protocol(channel_type)
    url = build_models_url(base_url, proto)
    headers = append_auth_and_custom_headers(proto, api_key, custom_headers, include_content_type=False)
    status, body = _http("GET", url, headers, None, timeout)
    if not 200 <= status < 300:
        return FetchResult((), status)
    return FetchResult(tuple(parse_models_response(proto, body)))


def build_probe_payload(proto: ProtocolKind, model: str) -> bytes:
    """构造最小 LLM 请求体（max_tokens=1），形状按协议族区分。"""
    match proto:
        case ProtocolKind.GEMINI:
            payload: dict[str, Any] = {"contents": [{"parts": [{"text": "hi"}]}], "generationConfig": {"maxOutputTokens": 1}}
        case ProtocolKind.OPENAI_RESPONSES:
            payload = {"model": model, "input": "hi", "max_output_tokens": 1}
        case _:
            payload = {"model": model, "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]}
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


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
) -> ProbeResult:
    """向上游发一次最小 LLM 请求；2xx 视为 ok，其余记 HTTP 状态与截断的错误体。"""
    start_ms = int(time.monotonic() * 1000)
    proto = normalize_protocol(channel_type)
    try:
        url = build_probe_url(base_url, proto, model)
        headers = append_auth_and_custom_headers(proto, api_key, custom_headers, include_content_type=True)
        payload = build_probe_payload(proto, model)
    except Exception as exc:  # noqa: BLE001
        return ProbeResult(False, 0, 0, exc.__class__.__name__, model)
    try:
        status, body = _http("POST", url, headers, payload, timeout)
    except Exception as exc:  # noqa: BLE001 - 网络错误统一为失败结果
        return ProbeResult(False, 0, max(0, int(time.monotonic() * 1000) - start_ms), exc.__class__.__name__, model)
    latency = max(0, int(time.monotonic() * 1000) - start_ms)
    match status:
        case s if 200 <= s < 300:
            return ProbeResult(True, s, latency, "", model)
        case _:
            return ProbeResult(False, status, latency, f"HTTP {status}: {_sanitize_snippet(body)}", model)
