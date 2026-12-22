"""aiohttp 应用装配：中间件链、业务路由与静态前端回退。"""

from __future__ import annotations

from pathlib import Path

from aiohttp import web
from aiohttp.typedefs import Middleware

from .auth import AuthPolicy, make_auth_middleware
from .errors import error_middleware, not_found_middleware
from .routes import RouteSpec, add_routes


def create_app(
    routes: tuple[RouteSpec, ...] | list[RouteSpec] = (),
    *,
    auth_policy: AuthPolicy | None = None,
    jwt_secret: str = "",
    web_root: str = "",
    max_body_bytes: int = 32 * 1024 * 1024,
    middlewares: tuple[Middleware, ...] = (),
) -> web.Application:
    """构建 aiohttp 应用：错误信封 → 404 → 鉴权 → 业务中间件 → 业务路由；静态前端挂载在最后。"""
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
                """静态前端回退：非 /api 与 /v1 的 GET 返回 index.html。"""
                path = request.path
                if path == "/api" or path.startswith("/api/") or path.startswith("/v1"):
                    raise web.HTTPNotFound()
                return web.FileResponse(index)

            for suffix in ("/", "/{tail:.*}"):
                app.router.add_get(suffix, spa_index, allow_head=True)
    return app
