"""Harness HTTP 的访问控制：私有实例按 owner_key 鉴权。

owner_key 为空时要求管理员角色（>= 10），否则要求 user_key 等于 owner_key。
"""

from __future__ import annotations

from .runtime import RouterRuntime


class Unavailable(Exception):
    """Harness 运行时未启用或未装配。"""


class Forbidden(Exception):
    """调用者不是本实例的 owner。"""


def require_runtime(app_context: object | None, user_key: str | None, user_role: int | None) -> RouterRuntime:
    """取出并鉴权 Harness 运行时；app_context 不是 RouterRuntime 时视为未装配。"""
    if not isinstance(app_context, RouterRuntime):
        raise Unavailable()
    runtime = app_context
    if runtime.owner_key == "":
        if (user_role or 0) < 10:
            raise Forbidden()
    elif runtime.owner_key != user_key:
        raise Forbidden()
    return runtime
