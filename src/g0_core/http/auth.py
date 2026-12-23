"""Bearer 鉴权中间件：按路由声明的 Access 放行或返回统一错误信封。"""

from __future__ import annotations

from typing import Any, Protocol

from aiohttp import web
from aiohttp.typedefs import Handler, Middleware

from .errors import json_error
from .routes import Access

ADMIN_ROLE = 10


class AuthPolicy(Protocol):
    """产品注入的认证策略：解析 Bearer access token 并返回不透明 claims。"""

    def verify_access(self, token: str, jwt_secret: str) -> Any:
        """解析 Bearer access token 并返回不透明 claims。"""
        ...

    def claim_sub(self, claims: Any) -> str:
        """取 claims 里的用户标识。"""
        ...

    def claim_role(self, claims: Any) -> int:
        """取 claims 里的角色等级。"""
        ...


# aiohttp 的请求存储键用 RequestKey，避免字符串键的警告与冲突。
CLAIMS_KEY: web.RequestKey[Any] = web.RequestKey("kymido.claims", object)
USER_KEY: web.RequestKey[str] = web.RequestKey("kymido.user_key", str)
ROLE_KEY: web.RequestKey[int] = web.RequestKey("kymido.role", int)


def make_auth_middleware(policy: AuthPolicy | None, jwt_secret: str) -> Middleware:
    """生成鉴权中间件：PUBLIC 放行，USER/ADMIN 需要有效 Bearer token。"""

    @web.middleware
    async def auth_middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
        """按路由的 Access 级别校验 Bearer token，并把 claims 写入 request。"""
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
