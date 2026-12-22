"""HTTP 路由声明与注册：访问级别、路由规格与写入 aiohttp 路由器。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from aiohttp import web
from aiohttp.typedefs import Handler


class Access(Enum):
    """路由访问级别：public 放行、user 需登录、admin 需管理员角色。"""

    PUBLIC = "public"
    USER = "user"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True)
class RouteSpec:
    """一条 HTTP 路由：方法、路径、handler 与访问级别。"""

    method: str
    path: str
    handler: Handler
    access: Access = Access.ADMIN


def add_routes(app: web.Application, routes: tuple[RouteSpec, ...] | list[RouteSpec]) -> None:
    """把路由表注册到 aiohttp 路由器；访问级别挂在 handler 上供中间件读取。"""
    for route in routes:
        setattr(route.handler, "kymido_access", route.access)
        app.router.add_route(route.method, route.path, route.handler)
