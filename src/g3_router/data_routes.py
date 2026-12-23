"""数据面 HTTP 路由：/v1 与 /v1beta 的协议转发入口。

路由表（全部 `Access.PUBLIC`，不做鉴权闸）：
- `POST /v1/chat/completions`：OpenAI Chat Completions 入站；
- `POST /v1/responses`：OpenAI Responses 入站；
- `POST /v1/messages`：Anthropic Messages 入站；
- `POST /v1beta/models/{model}:generateContent` 与 `:streamGenerateContent`：Gemini 入站；
- `POST /v1/{tail:.*}`：其余 /v1 路径按 passthrough 原样转发。

每个入口只做三件事：用 `await request.read()` 取原始请求体（不先解析再重序列化，
保持 passthrough 字节一致）、用 `protocol_for_path(request.path)` 解析入站协议并从 JSON 的
`model` 字段或 Gemini URL 路径取模型名、交给 `Forwarder` 转发并把结果（含流式分片）
用 `web.StreamResponse` 写回。

错误信封：`{"error": {"code", "message", "type"}}`。
- 缺 model / 入站请求体无法解码 → 400 `bad_request`；
- 未知模型（`ModelNotFound`）→ 404 `no_candidate`；
- 无法识别的 Gemini 动作 → 404 `not_found`；
- 全部候选冷却中（`AllCandidatesUnavailable`）→ 有剩余冷却时 429 `rate_limited` + `Retry-After`
  （秒，向上取整），无剩余冷却时 503 `catalog_not_ready`；
- 上游失败（`ModelCallError`）：`AuthenticationFailed` → 401 `invalid_api_key`，
  `Timeout` → 504 `upstream_error`，其余 → 502 `upstream_error`。
"""

from __future__ import annotations

import math
from typing import Any

from aiohttp import web

from g0_core.harness_types.model_contract import ModelCallError
from g0_core.http.routes import Access, RouteSpec
from g1_model_request.forward import (
    AllCandidatesUnavailable,
    ForwardResult,
    Forwarder,
    InvalidRequest,
    ModelNotFound,
    extract_model,
    extract_model_from_path,
)
from g1_model_request.protocol.ir import Protocol
from g1_model_request.protocol.registry import protocol_for_path

FORWARDER_KEY: web.AppKey[Forwarder] = web.AppKey("kymido.forwarder", Forwarder)

GEMINI_ACTIONS = (":generateContent", ":streamGenerateContent")


def _error_type(status: int) -> str:
    """HTTP 状态 → OpenAI 风格的错误 type。"""
    match status:
        case 401:
            return "authentication_error"
        case 403:
            return "permission_error"
        case 404:
            return "not_found"
        case 429:
            return "rate_limit_error"
        case 500 | 502 | 503 | 504:
            return "api_error"
        case _:
            return "invalid_request_error"


def _error_response(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> web.Response:
    """数据面错误信封：`{"error": {"code", "message", "type"}}`。"""
    payload: dict[str, Any] = {"error": {"code": code, "message": message, "type": _error_type(status)}}
    return web.json_response(payload, status=status, headers=headers)


def _unavailable_response(exc: AllCandidatesUnavailable) -> web.Response:
    """全部候选冷却中：有剩余冷却时 429 + Retry-After（秒，向上取整），否则 503。"""
    if exc.retry_after_ms > 0:
        seconds = max(1, math.ceil(exc.retry_after_ms / 1000))
        return _error_response(
            429,
            "rate_limited",
            "all candidates are cooling down",
            headers={"Retry-After": str(seconds)},
        )
    return _error_response(503, "catalog_not_ready", "all candidates are unavailable")


def _model_error_response(exc: ModelCallError) -> web.Response:
    """上游失败的 ModelCallError → 对应的 HTTP 状态与错误码。"""
    match exc.kind:
        case "AuthenticationFailed":
            return _error_response(401, "invalid_api_key", str(exc) or "upstream authentication failed")
        case "Timeout":
            return _error_response(504, "upstream_error", str(exc) or "upstream timeout")
        case _:
            return _error_response(502, "upstream_error", str(exc) or "upstream error")


async def _write_result(request: web.Request, result: ForwardResult) -> web.StreamResponse:
    """把转发结果按上游状态码、内容类型与分片写回客户端。"""
    response = web.StreamResponse(status=result.status, headers={"Content-Type": result.content_type})
    prepared = False
    try:
        await response.prepare(request)
        prepared = True
        async for chunk in result.chunks:
            if chunk:
                await response.write(chunk)
    except BaseException:
        await result.close()
        raise
    finally:
        if prepared:
            await response.write_eof()
    return response


async def _handle_forward(request: web.Request) -> web.StreamResponse:
    """数据面统一入口：按路径解析协议，读原始请求体、取模型名、转发并写回。"""
    forwarder = request.app.get(FORWARDER_KEY)
    if forwarder is None:
        return _error_response(503, "catalog_not_ready", "forwarder unavailable")
    protocol = protocol_for_path(request.path)
    if protocol is Protocol.GEMINI and not request.path.endswith(GEMINI_ACTIONS):
        return _error_response(404, "not_found", "unknown gemini action")
    body = await request.read()
    model = extract_model_from_path(request.path) if protocol is Protocol.GEMINI else extract_model(body)
    if not model:
        return _error_response(400, "bad_request", "model is required")
    try:
        result = await forwarder.forward(
            method=request.method,
            protocol=protocol,
            body=body,
            model=model,
            path=request.path,
            query=request.query_string,
        )
    except InvalidRequest as exc:
        return _error_response(400, "bad_request", str(exc))
    except ModelNotFound as exc:
        return _error_response(404, "no_candidate", f"no candidate for model: {exc.model}")
    except AllCandidatesUnavailable as exc:
        return _unavailable_response(exc)
    except ModelCallError as exc:
        return _model_error_response(exc)
    return await _write_result(request, result)


async def handle_chat(request: web.Request) -> web.StreamResponse:
    """POST /v1/chat/completions：OpenAI Chat Completions 入站。"""
    return await _handle_forward(request)


async def handle_responses(request: web.Request) -> web.StreamResponse:
    """POST /v1/responses：OpenAI Responses 入站。"""
    return await _handle_forward(request)


async def handle_messages(request: web.Request) -> web.StreamResponse:
    """POST /v1/messages：Anthropic Messages 入站。"""
    return await _handle_forward(request)


async def handle_gemini(request: web.Request) -> web.StreamResponse:
    """POST /v1beta/models/{model}:generateContent 与 :streamGenerateContent 入站。"""
    return await _handle_forward(request)


async def handle_passthrough(request: web.Request) -> web.StreamResponse:
    """POST /v1/{tail}：未列出协议的 /v1 路径按 passthrough 原样转发。"""
    return await _handle_forward(request)


ROUTES: tuple[RouteSpec, ...] = (
    RouteSpec("POST", "/v1/chat/completions", handle_chat, Access.PUBLIC),
    RouteSpec("POST", "/v1/responses", handle_responses, Access.PUBLIC),
    RouteSpec("POST", "/v1/messages", handle_messages, Access.PUBLIC),
    RouteSpec("POST", "/v1beta/models/{model_action}", handle_gemini, Access.PUBLIC),
    RouteSpec("POST", "/v1/{tail:.*}", handle_passthrough, Access.PUBLIC),
)

routes = ROUTES
