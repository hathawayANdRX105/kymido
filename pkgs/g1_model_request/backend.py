"""模型后端的传输契约：把已编码的请求体交给具体后端并返回响应字节流。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol


class BackendResponse(Protocol):
    """模型后端回答的最小响应面：状态码、内容类型与字节体（可流式）。"""

    status: int
    content_type: str
    body: bytes

    def iter_bytes(self) -> Iterable[bytes]:
        """响应体的分片迭代（流式回答时逐块产出）。"""
        ...


class ModelBackend(Protocol):
    """模型后端：接收已编码的 OpenAI 兼容请求体，返回回答。"""

    def complete(self, body: bytes) -> BackendResponse:
        """执行一次模型调用；失败抛 ModelCallError 或由实现映射的异常。"""
        ...
