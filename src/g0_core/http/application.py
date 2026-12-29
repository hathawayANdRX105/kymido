"""aiohttp 应用装配：中间件链、业务路由与静态前端回退。"""

from __future__ import annotations

from pathlib import Path

from aiohttp import web
from aiohttp.typedefs import Handler, Middleware

from .auth import AuthPolicy, make_auth_middleware
from .errors import error_middleware, not_found_middleware
from .routes import RouteSpec, add_routes

# Python 的 mimetypes 不认识这些扩展名，回退会被当成文本或 octet-stream；字体与图标需要
# 正确的 MIME 才会被浏览器采用。
EXTRA_CONTENT_TYPES: dict[str, str] = {
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".webp": "image/webp",
    ".svgz": "image/svg+xml",
}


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
        if (root / "index.html").is_file():
            for suffix in ("/", "/{tail:.*}"):
                app.router.add_get(suffix, _spa_handler(root), allow_head=True)
    return app


def _spa_handler(root: Path) -> Handler:
    """静态前端回退：web_root 内真实存在的文件按原样回，其余 GET 回 index.html。

    只有 /assets 走 add_static 时，publicDir 里其余目录（fonts/ 等）会被回退成
    index.html：后端直接服务静态构建时，字体与图标静默失效。
    """

    async def handle(request: web.Request) -> web.StreamResponse:
        """非 /api 与 /v1 的 GET：先试 web_root 内的真实文件，否则回 index.html。"""
        path = request.path
        if path == "/api" or path.startswith("/api/") or path.startswith("/v1"):
            raise web.HTTPNotFound()
        direct = _static_file(root, path)
        if direct is not None:
            return web.FileResponse(direct, headers=_content_headers(direct))
        return web.FileResponse(root / "index.html")

    return handle


def _static_file(root: Path, path: str) -> Path | None:
    """web_root 内真实存在的静态文件；越出 root、指向目录或不存在时返回 None。"""
    candidate = (root / path.lstrip("/")).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def _content_headers(file_path: Path) -> dict[str, str]:
    """为 mimetypes 不认识的扩展名补 Content-Type；已知扩展名不覆盖。"""
    content_type = EXTRA_CONTENT_TYPES.get(file_path.suffix.lower())
    return {"Content-Type": content_type} if content_type else {}
