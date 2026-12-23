from enum import Enum


class Code(str, Enum):
    """跨层归一化的错误码。"""

    INVALID_API_KEY = "invalid_api_key"
    TOKEN_EXPIRED = "token_expired"
    INSUFFICIENT_QUOTA = "insufficient_quota"
    MODEL_FORBIDDEN = "model_forbidden"
    RATE_LIMITED = "rate_limited"
    NO_CANDIDATE = "no_candidate"
    BAD_REQUEST = "bad_request"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    UNAUTHORIZED = "unauthorized"
    UPSTREAM_ERROR = "upstream_error"
    CATALOG_NOT_READY = "catalog_not_ready"
    INTERNAL = "internal"

    def status(self) -> int:
        """该错误码对应的 HTTP 状态码。"""
        return _STATUS[self]

    def retryable(self) -> bool:
        """换一个上游是否可能成功。"""
        return self in (Code.RATE_LIMITED, Code.UPSTREAM_ERROR, Code.CATALOG_NOT_READY)


_STATUS: dict[Code, int] = {
    Code.INVALID_API_KEY: 401,
    Code.TOKEN_EXPIRED: 401,
    Code.UNAUTHORIZED: 401,
    Code.INSUFFICIENT_QUOTA: 402,
    Code.MODEL_FORBIDDEN: 403,
    Code.FORBIDDEN: 403,
    Code.BAD_REQUEST: 400,
    Code.NOT_FOUND: 404,
    Code.NO_CANDIDATE: 404,
    Code.CONFLICT: 409,
    Code.RATE_LIMITED: 429,
    Code.UPSTREAM_ERROR: 502,
    Code.CATALOG_NOT_READY: 503,
    Code.INTERNAL: 500,
}


class CodedError(Exception):
    """带稳定字符串 code 与人类可读 message 的领域失败（各业务域继承它）。

    `status` 缺省由 code 推导（常见冲突/缺失/上游错误），也可显式传入。
    """

    _STATUS_BY_CODE: dict[str, int] = {
        "not_found": 404,
        "alias_taken": 409,
        "name_taken": 409,
        "conflict": 409,
        "forbidden": 403,
        "upstream_error": 502,
        "internal": 500,
    }

    def __init__(self, code: str, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status if status is not None else self._STATUS_BY_CODE.get(code, 400)


class Error(Exception):
    """携带错误码与人类可读消息的领域失败。"""

    def __init__(self, code: Code, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def status(self) -> int:
        """HTTP 状态码（取自错误码）。"""
        return self.code.status()
