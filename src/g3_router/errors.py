"""HTTP 失败信封：把内部异常与业务错误映射成稳定的 (status, code, message)。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from g0_core.core import CodedError

from .authz import Forbidden, Unavailable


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
    """把内部错误或业务错误映射成 (status, code, message) 三元组。

    CodedError 自带状态与 code；Forbidden→403、Unavailable→503；
    Harness 内部错误按 kind（或类名）查表；查不到的一律归为 502 协议错误。
    """
    match exc:
        case CodedError():
            return FailureView(exc.status, exc.code, exc.message)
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
