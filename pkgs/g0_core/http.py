"""管理面 HTTP 服务（aiohttp）。

直接使用 aiohttp 的应用、路由、中间件与响应对象：
- 鉴权是 `auth_middleware`，按路由声明的 `Access` 放行或返回统一错误信封；
- 路由由 `add_routes` 注册到 aiohttp 的 `UrlDispatcher`，`:key` 路径参数由
  aiohttp 解析到 `request.match_info`；
- 静态前端用 aiohttp 的 `add_static`，`/api/*` 之外的 GET/HEAD 回退到
  `index.html`；
- 流式响应（NDJSON / SSE）用 `web.StreamResponse` 逐块写出。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Protocol

from aiohttp import web
from aiohttp.typedefs import Handler, Middleware

from g0_core.core import Code, Error as DomainError

ADMIN_ROLE = 10

class Access(Enum):
    """路由访问级别：public 放行、user 需登录、admin 需管理员角色。"""
    PUBLIC = "public"
    USER = "user"
    ADMIN = "admin"


class AuthPolicy(Protocol):
    """产品注入的认证策略：解析 Bearer access token 并返回不透明 claims。"""

    def verify_access(self, token: str, jwt_secret: str) -> Any: ...

    def claim_sub(self, claims: Any) -> str: ...

    def claim_role(self, claims: Any) -> int: ...


@dataclass(frozen=True, slots=True)
class RouteSpec:
    """一条 HTTP 路由：方法、路径、handler 与访问级别。"""
    method: str
    path: str
    handler: Handler
    access: Access = Access.ADMIN


# aiohttp 的请求存储键用 RequestKey，避免字符串键的警告与冲突。
CLAIMS_KEY: web.RequestKey[Any] = web.RequestKey("kymido.claims", object)
USER_KEY: web.RequestKey[str] = web.RequestKey("kymido.user_key", str)
ROLE_KEY: web.RequestKey[int] = web.RequestKey("kymido.role", int)


def json_error(code: str, message: str, status: int) -> web.Response:
    """统一错误信封：{"code": ..., "message": ...}。"""
    return web.json_response({"code": code, "message": message}, status=status)


def domain_error_response(exc: DomainError) -> web.Response:
    """把 DomainError 转成统一错误信封响应。"""
    return json_error(exc.code.value, exc.message, exc.status)


@web.middleware
async def error_middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
    """把 DomainError 转成统一错误信封；其余异常交给 aiohttp 默认处理。"""
    try:
        return await handler(request)
    except DomainError as exc:
        return domain_error_response(exc)
    except web.HTTPException:
        raise


def make_auth_middleware(policy: AuthPolicy | None, jwt_secret: str) -> Middleware:
    """生成鉴权中间件：PUBLIC 放行，USER/ADMIN 需要有效 Bearer token。"""

    @web.middleware
    async def auth_middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
        access: Access | None = getattr(request.match_info.handler, "kymido_access", None)
        if access is None or access is Access.PUBLIC:
            return await handler(request)
        bearer = request.headers.get("Authorization", "")
        if not bearer.startswith("Bearer "):
            return json_error("unauthorized", "missing bearer token", 401)
        if policy is None:
            return json_error("internal", "auth policy unavailable", 500)
        try:
            claims = policy.verify_access(bearer[len("Bearer ") :], jwt_secret)
        except Exception as exc:  # noqa: BLE001 - 策略错误映射到统一信封
            if exc.__class__.__name__ == "TokenExpired":
                return json_error("token_expired", "token expired", 401)
            return json_error("invalid_api_key", "invalid token", 401)
        role = policy.claim_role(claims)
        if access is Access.ADMIN and role < ADMIN_ROLE:
            return json_error("forbidden", "admin role required", 403)
        request[CLAIMS_KEY] = claims
        request[USER_KEY] = policy.claim_sub(claims)
        request[ROLE_KEY] = role
        return await handler(request)

    return auth_middleware


def add_routes(app: web.Application, routes: tuple[RouteSpec, ...] | list[RouteSpec]) -> None:
    """把路由表注册到 aiohttp 路由器；访问级别挂在 handler 上供中间件读取。"""
    for route in routes:
        setattr(route.handler, "kymido_access", route.access)
        app.router.add_route(route.method, route.path, route.handler)



@web.middleware
async def not_found_middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
    """未知路径返回统一错误信封（JSON 404），而不是 aiohttp 默认的纯文本 404。"""
    try:
        return await handler(request)
    except web.HTTPNotFound:
        if request.path.startswith("/api/"):
            return json_error("not_found", "not found", 404)
        raise


def create_app(
    routes: tuple[RouteSpec, ...] | list[RouteSpec] = (),
    *,
    auth_policy: AuthPolicy | None = None,
    jwt_secret: str = "",
    web_root: str = "",
    max_body_bytes: int = 32 * 1024 * 1024,
    middlewares: tuple[Middleware, ...] = (),
) -> web.Application:
    """构建 aiohttp 应用：错误信封 → 鉴权 → 业务路由；静态前端挂载在最后。"""
    chain = [error_middleware, not_found_middleware, make_auth_middleware(auth_policy, jwt_secret), *middlewares]
    app = web.Application(middlewares=chain, client_max_size=max_body_bytes)
    add_routes(app, routes)
    if web_root:
        root = Path(web_root).resolve()
        if (root / "assets").is_dir():
            app.router.add_static("/assets", root / "assets")
        index = root / "index.html"
        if index.is_file():

            async def spa_index(request: web.Request) -> web.StreamResponse:
                return web.FileResponse(index)

            for suffix in ("/", "/{tail:.*}"):
                app.router.add_get(suffix, spa_index, allow_head=True)
    return app


async def read_json(request: web.Request) -> Any:
    """读取并解析 JSON 请求体；非法 JSON 抛 DomainError(bad_request)。"""
    try:
        return await request.json()
    except Exception as exc:  # noqa: BLE001 - 解析失败统一 400
        raise DomainError(Code.BAD_REQUEST, "invalid json body") from exc


async def stream_response(request: web.Request, content_type: str, chunks: AsyncIterator[bytes], status: int = 200) -> web.StreamResponse:
    """逐块写出流式响应（NDJSON / SSE）。"""
    out = web.StreamResponse(status=status, headers={"Content-Type": content_type})
    await out.prepare(request)
    try:
        async for chunk in chunks:
            if chunk:
                await out.write(chunk)
    finally:
        await out.write_eof()
    return out

