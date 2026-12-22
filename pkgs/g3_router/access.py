"""Harness HTTP 的访问控制与错误映射。

私有实例按 owner_key 鉴权：owner_key 为空时要求管理员角色（>= 10），
否则要求 user_key 等于 owner_key。`failure_view` 把内部错误映射成统一信封。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .runtime import RouterRuntime


class Unavailable(Exception):
    """Harness 运行时未启用或未装配。"""


class Forbidden(Exception):
    """调用者不是本实例的 owner。"""


class FailureCode(StrEnum):
    """失败信封里的稳定 code 词。"""

    FORBIDDEN = "forbidden"
    HARNESS_BUSY = "harness_busy"
    HARNESS_CONFLICT = "harness_conflict"
    HARNESS_UNKNOWN_SESSION = "harness_unknown_session"
    HARNESS_UNAVAILABLE = "harness_unavailable"
    BAD_REQUEST = "bad_request"
    HARNESS_PROTOCOL_ERROR = "harness_protocol_error"


@dataclass(frozen=True, slots=True)
class FailureView:
    """一次失败对应的 HTTP 状态、稳定 code 与消息。"""

    status: int
    code: str
    message: str


def require_runtime(app_context: object | None, user_key: str | None, user_role: int | None) -> RouterRuntime:
    """取出并鉴权 Harness 运行时；app_context 不是 RouterRuntime 时视为未装配。"""
    match app_context:
        case RouterRuntime() as runtime:
            pass
        case _:
            raise Unavailable()
    match runtime.owner_key:
        case "":
            if (user_role or 0) < 10:
                raise Forbidden()
        case owner:
            if owner != user_key:
                raise Forbidden()
    return runtime


# 错误的 kind（或类名）→ (status, code)。查不到的一律归为 502 协议错误。
_STATUS_BY_KIND: dict[str, tuple[int, str]] = {
    "Busy": (409, FailureCode.HARNESS_BUSY.value),
    "StreamBusy": (409, FailureCode.HARNESS_BUSY.value),
    "Conflict": (409, FailureCode.HARNESS_CONFLICT.value),
    "SessionNotArchived": (409, FailureCode.HARNESS_CONFLICT.value),
    "HistoryConflict": (409, FailureCode.HARNESS_CONFLICT.value),
    "InvalidHistory": (409, FailureCode.HARNESS_CONFLICT.value),
    "UnknownSession": (404, FailureCode.HARNESS_UNKNOWN_SESSION.value),
    "SessionNotFound": (404, FailureCode.HARNESS_UNKNOWN_SESSION.value),
    "AgentNotFound": (404, FailureCode.HARNESS_UNKNOWN_SESSION.value),
    "ModelRequired": (400, FailureCode.BAD_REQUEST.value),
    "InvalidPath": (400, FailureCode.BAD_REQUEST.value),
    "InvalidArguments": (400, FailureCode.BAD_REQUEST.value),
    "InvalidInput": (400, FailureCode.BAD_REQUEST.value),
}


def failure_view(exc: BaseException) -> FailureView:
    """把内部错误映射成 (status, code, message) 三元组。

    Forbidden→403、Busy→409、未知会话→404、参数类→400、未启用→503，
    其余归为 502 协议错误。
    """
    match exc:
        case Forbidden():
            return FailureView(403, FailureCode.FORBIDDEN.value, str(exc) or "Forbidden")
        case Unavailable():
            return FailureView(503, FailureCode.HARNESS_UNAVAILABLE.value, "Unavailable")
    kind = getattr(exc, "kind", None)
    key = kind if isinstance(kind, str) else exc.__class__.__name__
    found = _STATUS_BY_KIND.get(key)
    if found is None:
        return FailureView(502, FailureCode.HARNESS_PROTOCOL_ERROR.value, key)
    status, code = found
    return FailureView(status, code, key)
