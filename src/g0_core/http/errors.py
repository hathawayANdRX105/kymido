"""统一错误信封与错误中间件：DomainError 与 CodedError 都转成 `{code, message}`。"""

from __future__ import annotations

from aiohttp import web
from aiohttp.typedefs import Handler

from g0_core.core import CodedError, Error as DomainError


def json_error(code: str, message: str, status: int) -> web.Response:
    """统一错误信封：{"code": ..., "message": ...}。"""
    return web.json_response({"code": code, "message": message}, status=status)


def domain_error_response(exc: DomainError) -> web.Response:
    """把 DomainError 转成统一错误信封响应。"""
    return json_error(exc.code.value, exc.message, exc.status)


@web.middleware
async def error_middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
    """把 DomainError 与 CodedError 转成统一错误信封；其余异常交给 aiohttp 默认处理。"""
    try:
        return await handler(request)
    except DomainError as exc:
        return domain_error_response(exc)
    except CodedError as exc:
        return json_error(exc.code, exc.message, exc.status)
    except web.HTTPException:
        raise


@web.middleware
async def not_found_middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
    """未知路径返回统一错误信封（JSON 404），而不是 aiohttp 默认的纯文本 404。"""
    try:
        return await handler(request)
    except web.HTTPNotFound:
        if request.path.startswith("/api/"):
            return json_error("not_found", "not found", 404)
        raise
