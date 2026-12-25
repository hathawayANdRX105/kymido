"""上游端点与请求头：按协议拼 URL、派生认证头与自定义请求头。

数据面转发（`g1_model_request.forward`）与管理面探活（`g2_model.upstream_probe`）共用，
保证两处拼出的 URL 与认证头一致。
"""

from __future__ import annotations

from typing import Any

from g0_core.catalog_types import ChannelSettings

from .protocol.ir import Protocol


def trim_base_url(base_url: str) -> str:
    """去掉首尾空白与末尾斜杠。"""
    return base_url.strip().rstrip("/")


def _with_v1(base: str, suffix: str) -> str:
    """在 base 上拼 /v1/<suffix>；base 已以 /v1 结尾时不重复拼。"""
    return f"{base}/{suffix}" if base.endswith("/v1") else f"{base}/v1/{suffix}"


def _gemini_prefix(base: str) -> str:
    """Gemini 的版本段前缀：base 已以 /v1beta 或 /v1 结尾时不重复拼。"""
    return base if base.endswith(("/v1beta", "/v1")) else f"{base}/v1beta"


def build_models_url(base_url: str, proto: Protocol) -> str:
    """模型列表 URL：Gemini 走 /v1beta/models，其余走 /v1/models。"""
    base = trim_base_url(base_url)
    if proto is Protocol.GEMINI:
        return f"{_gemini_prefix(base)}/models"
    return _with_v1(base, "models")


def build_probe_url(base_url: str, proto: Protocol, model: str) -> str:
    """探活请求 URL：按协议族选 /chat/completions、/messages、:generateContent 或 /responses。"""
    base = trim_base_url(base_url)
    match proto:
        case Protocol.MESSAGES:
            return _with_v1(base, "messages")
        case Protocol.GEMINI:
            return f"{_gemini_prefix(base)}/models/{model}:generateContent"
        case Protocol.RESPONSES:
            return _with_v1(base, "responses")
        case _:
            return _with_v1(base, "chat/completions")


def build_generate_url(base_url: str, model: str, *, stream: bool) -> str:
    """Gemini 生成 URL：流式端点必须带 `?alt=sse` 才返回 SSE。"""
    prefix = _gemini_prefix(trim_base_url(base_url))
    if stream:
        return f"{prefix}/models/{model}:streamGenerateContent?alt=sse"
    return f"{prefix}/models/{model}:generateContent"


def build_request_url(
    base_url: str,
    proto: Protocol,
    model: str = "",
    *,
    stream: bool = False,
) -> str:
    """数据面转发 URL：按上游协议拼路径；passthrough 只用 base（调用方再拼原路径）。"""
    base = trim_base_url(base_url)
    match proto:
        case Protocol.CHAT:
            return _with_v1(base, "chat/completions")
        case Protocol.RESPONSES:
            return _with_v1(base, "responses")
        case Protocol.MESSAGES:
            return _with_v1(base, "messages")
        case Protocol.GEMINI:
            return build_generate_url(base, model, stream=stream)
        case _:
            return base


def build_passthrough_url(base_url: str, path: str, query: str = "") -> str:
    """passthrough 转发：保留入站路径与查询串。"""
    base = trim_base_url(base_url)
    trimmed = path.lstrip("/")
    url = f"{base}/{trimmed}" if trimmed else base
    return f"{url}?{query}" if query else url


def headers_from_settings(settings: Any) -> list[tuple[str, str]]:
    """渠道 settings 里的字符串键值对作为自定义请求头。

    `settings` 可以是原始 JSON 对象（管理面视图的 dict），也可以是 `ChannelSettings`。
    """
    if isinstance(settings, ChannelSettings):
        headers: object = settings.headers
    elif isinstance(settings, dict):
        headers = settings.get("headers")
    else:
        headers = None
    if not isinstance(headers, dict):
        return []
    return [(str(name), value) for name, value in headers.items() if isinstance(value, str)]


def _custom_headers_override_auth(custom: list[tuple[str, str]], proto: Protocol) -> bool:
    auth_name = "x-goog-api-key" if proto is Protocol.GEMINI else "x-api-key" if proto is Protocol.MESSAGES else "authorization"
    return any(name.lower() == auth_name for name, _ in custom)


DEFAULT_USER_AGENT = "kymido/0.1"


def append_auth_and_custom_headers(
    proto: Protocol,
    api_key: str,
    custom: list[tuple[str, str]],
    *,
    include_content_type: bool,
) -> dict[str, str]:
    """组装请求头：默认认证头按协议派生，默认 UA 标识来源，自定义头优先于默认。"""
    headers: dict[str, str] = {"user-agent": DEFAULT_USER_AGENT}
    if include_content_type:
        headers["content-type"] = "application/json"
    if api_key and not _custom_headers_override_auth(custom, proto):
        match proto:
            case Protocol.MESSAGES:
                headers["x-api-key"] = api_key
                headers["anthropic-version"] = "2023-06-01"
            case Protocol.GEMINI:
                headers["x-goog-api-key"] = api_key
            case _:
                headers["authorization"] = f"Bearer {api_key}"
    for name, value in custom:
        if name:
            existing = next((key for key in headers if key.lower() == name.lower()), None)
            if existing is not None:
                del headers[existing]
            headers[name] = value
    return headers
