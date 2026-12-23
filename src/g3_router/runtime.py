"""Harness HTTP 适配层的运行时包装：持有 Host 与正在运行的 prompt 流。

领域状态与持久化归 g2_harness_runtime；本模块只做会话 id 解析、流登记
与 owner 鉴权。
"""

from __future__ import annotations

import threading

from g2_harness_runtime import Runtime as Host
from g2_harness_runtime.runtime import RuntimeConfig


class UnknownSession(Exception):
    """会话 id 无法解析成正整数。"""


def parse_session_id(text: str) -> int:
    """把会话号文本解析成正整数；非法抛 UnknownSession。"""
    try:
        value = int(text)
    except (TypeError, ValueError) as exc:
        raise UnknownSession(text) from exc
    if value <= 0:
        raise UnknownSession(text)
    return value


class RouterRuntime:
    """嵌入 Harness 的 HTTP 生命周期：Host + 每会话至多一条进行中的 prompt 流。"""

    def __init__(self, config: RuntimeConfig, owner_key: str = "") -> None:
        self.host = Host.open(config)
        self.owner_key = owner_key
        self._lock = threading.RLock()
        self.streams: dict[int, object] = {}

    def close(self) -> None:
        """关闭全部进行中的 prompt 流并关闭 Host。"""
        with self._lock:
            streams = list(self.streams.values())
            self.streams.clear()
        for stream in streams:
            close = getattr(stream, "close", None)
            if close is not None:
                close()
        self.host.close()

    def has_stream(self, session_id: int) -> bool:
        """该会话是否已有进行中的 prompt 流。"""
        with self._lock:
            return session_id in self.streams

    def register_stream(self, session_id: int, stream: object) -> None:
        """登记进行中的 prompt 流；同会话已有流时抛 StreamBusy。"""
        with self._lock:
            if session_id in self.streams:
                raise StreamBusy()
            self.streams[session_id] = stream

    def unregister_stream(self, session_id: int) -> None:
        """注销已结束的 prompt 流。"""
        with self._lock:
            self.streams.pop(session_id, None)

    def request_stream_cancel(self, session_id: int) -> None:
        """请求正在运行的 prompt 流取消。"""
        with self._lock:
            stream = self.streams.get(session_id)
        if stream is not None:
            cancel = getattr(stream, "request_cancel", None)
            if cancel is not None:
                cancel()

    def cancel(self, session_id_text: str) -> None:
        """取消会话正在运行的 turn 与 prompt 流。"""
        session_id = parse_session_id(session_id_text)
        with self._lock:
            stream = self.streams.get(session_id)
        if stream is not None:
            self.host.cancel(session_id)
            self.request_stream_cancel(session_id)


class StreamBusy(Exception):
    """同一会话已有进行中的 prompt 流。"""
