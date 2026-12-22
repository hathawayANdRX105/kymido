"""一次嵌入 turn 的 NDJSON 事件流（异步生成器，供 aiohttp StreamResponse 逐块写出）。

事件形状与尝试语义见 `event.py`：尝试编号从 `attempt_start` 递增，
text/reasoning/final 增量都带上它；response_reset 只透传，清理由视图层负责。
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from typing import Any

from g0_core.harness_types.record import Observer
from g0_core.harness_types.tool_contract import Call, Result
from g2_harness_runtime import PreparedTurn

from . import event
from .errors import failure_view
from .runtime import RouterRuntime, StreamBusy, parse_session_id

_SENTINEL: bytes | None = None


class PromptStream:
    """把一个 turn 的执行投影为 NDJSON 行异步生成器。

    同步的 Agent.run 在后台线程里跑，事件经 `asyncio.Queue` 交给事件循环；
    生成器结束时取消/等待后台线程收尾。
    """

    def __init__(
        self,
        runtime: RouterRuntime,
        session_id: int,
        prepared: PreparedTurn,
        text: str,
    ) -> None:
        self.runtime = runtime
        self.session_id = session_id
        self.prepared = prepared
        self.text = text
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[bytes | None] | None = None
        self._attempt = 0
        self._cancel_requested = False
        self._closed = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        """在给定事件循环上启动后台线程并建立事件队列。"""
        self._loop = loop
        self._queue = asyncio.Queue()
        self._thread = threading.Thread(target=self._run, name=f"prompt-{self.session_id}", daemon=True)
        self._thread.start()

    # ---- 取消 ----
    def request_cancel(self) -> None:
        """请求取消当前 turn。"""
        with self._lock:
            self._cancel_requested = True

    def close(self) -> None:
        """流关闭：请求取消并等后台线程收尾。"""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._cancel_requested = True
        self.runtime.host.cancel(self.session_id)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=5)

    # ---- 生产者（后台线程） ----
    def _enqueue(self, data: bytes | None) -> None:
        loop = self._loop
        queue = self._queue
        if loop is None or queue is None:
            return
        try:
            loop.call_soon_threadsafe(queue.put_nowait, data)
        except RuntimeError:
            pass  # 事件循环已关闭

    def _push(self, payload: dict[str, Any]) -> None:
        self._enqueue(event.encode_event(payload))

    def _on_delta(self, delta: tuple[str, Any]) -> None:
        kind, value = delta
        if kind == "attempt_start":
            self._attempt = int(value)
            self._push(event.response_start(self._attempt))
        elif kind == "attempt_reset":
            self._push(event.response_reset(int(value)))
        elif kind in ("text", "reasoning", "final"):
            self._push(event.text_event(kind, str(value), self._attempt))

    def _on_tool(self, value: tuple[str, Any]) -> None:
        kind, payload = value
        if kind == "call":
            call: Call = payload
            self._push(event.tool_start(call.id, call.name, call.arguments))
        else:
            result: Result = payload
            self._push(event.tool_end(result.call_id, result.failed, result.output))

    def _run(self) -> None:
        try:
            observer = Observer(on_delta=self._on_delta, on_tool=self._on_tool)
            try:
                turn = self.runtime.host.run_prepared(self.prepared, self.text, observer)
            except Exception as exc:  # noqa: BLE001 - 后台线程里统一转成 error + done 帧
                view = failure_view(exc)
                self._push(event.error_event(view.code))
                self._push(event.done_event("failed"))
                return
            message = event.stop_error(turn.reason)
            if message is not None:
                self._push(event.error_event(message))
            self._push(event.done_event(event.stop_wire(turn.reason)))
        finally:
            self.runtime.unregister_stream(self.session_id)
            self._enqueue(_SENTINEL)

    # ---- 消费者（事件循环） ----
    async def iter_lines(self) -> AsyncIterator[bytes]:
        """逐行产出 NDJSON 事件，流结束后停止。"""
        assert self._queue is not None
        while True:
            chunk = await self._queue.get()
            if chunk is None:
                break
            yield chunk

    @classmethod
    def create(
        cls,
        runtime: RouterRuntime,
        session_id_text: str,
        cwd: str | None,
        text: str,
        model_name: str,
        thinking: str,
        context_window: int,
    ) -> PromptStream:
        """校验会话、占位 turn 并登记流；失败时中止已占位的 turn。"""
        session_id = parse_session_id(session_id_text)
        if runtime.has_stream(session_id):
            raise StreamBusy()
        prepared = runtime.host.prepare_turn(session_id, cwd, model_name, thinking, context_window)
        stream = cls(runtime, session_id, prepared, text)
        try:
            runtime.register_stream(session_id, stream)
        except Exception:
            runtime.host.abort_prepared(prepared)
            raise
        return stream
