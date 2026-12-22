"""模型请求实现：把统一的 ModelRequest 编码成 OpenAI 兼容请求并解析回答。

调用方（Agent/runtime）只依赖 `g0_core.harness_types.model_contract.Model`；
本模块负责请求编码、把请求交给模型后端、解析返回的 JSON 或 SSE 字节流。
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from g0_core.harness_types import model_contract as types
from g0_core.harness_types.model_contract import (
    Model,
    ModelCallError,
    Request,
    RequestConfig,
    Response,
    Thinking,
)

from . import messages as messages_mod
from . import sse as sse_mod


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


@dataclass(slots=True)
class OpenAiConfig:
    """模型配置：默认模型名与模型后端引用。"""

    model: str = ""
    backend: ModelBackend | None = None


def _encode_body(value: Request, model_name: str) -> bytes:
    """把一次模型请求编码为 OpenAI /chat/completions 的 JSON 请求体。"""
    messages: list[dict[str, Any]] = []
    if value.system:
        messages.append(messages_mod.message("system", value.system))
    if value.reminder:
        messages.append(messages_mod.message("system", value.reminder))
    messages_mod.append_history(messages, value.history, value.context_options)

    body: dict[str, Any] = {"model": model_name, "messages": messages, "stream": True}
    tools = messages_mod.build_tools(value.tools)
    if tools is not None:
        body["tools"] = tools
    config = value.request_config
    if config is not None:
        effort = config.thinking.wire()
        if effort is not None:
            body["reasoning_effort"] = effort
        if config.output_max > 0:
            body["max_tokens"] = config.output_max
    return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _read_sse(response: BackendResponse, sink: types.DeltaSink | None) -> Response:
    """把后端的 SSE 字节流累积成完整 Response。"""
    accumulator = sse_mod.Accumulator(sink)
    pending: list[bytes] = []
    if response.body:
        sse_mod.consume_bytes(accumulator, pending, response.body)
    for chunk in response.iter_bytes():
        if accumulator.done:
            break
        if chunk:
            sse_mod.consume_bytes(accumulator, pending, chunk)
    if not accumulator.done and pending:
        # 最后一行没有换行符：补一次收尾解析。
        accumulator.consume_line(b"".join(pending).decode("utf-8", "replace"))
    return accumulator.finish()


def _status_to_error(status: int) -> ModelCallError:
    """HTTP 状态 → 模型错误分类：401/403 鉴权失败，408/429/5xx 上游不可用，其余 Failed。"""
    if status in (401, 403):
        return ModelCallError("AuthenticationFailed")
    if status in (408, 429) or status >= 500:
        return ModelCallError("UpstreamUnavailable")
    return ModelCallError("Failed")


class OpenAiModel:
    """实现 Model 协议：把请求编码后交给模型后端，解析返回的 SSE 或 JSON。"""

    def __init__(self, config: OpenAiConfig, session_config: RequestConfig | None = None) -> None:
        self._config = config
        self._session_config = session_config or RequestConfig()

    def request(self, value: Request) -> Response:
        """发起一次模型请求：编码 → 后端调用 → 状态检查 → SSE/JSON 解析。"""
        effective = value.request_config or self._session_config
        model_name = effective.model or self._config.model
        body = _encode_body(value, model_name)
        backend = self._config.backend
        if backend is None:
            raise ModelCallError("Failed", "no model backend configured")
        try:
            response = backend.complete(body)
        except ModelCallError:
            raise
        except Exception as exc:  # noqa: BLE001 - 传输层错误统一映射
            raise ModelCallError("ReadFailed", str(exc)) from exc

        if response.status != 200:
            raise _status_to_error(response.status)
        if "text/event-stream" in response.content_type:
            return _read_sse(response, value.sink)
        parsed = messages_mod.parse_response(response.body)
        if value.sink is not None:
            if parsed.reasoning:
                value.sink(("reasoning", parsed.reasoning))
            if parsed.text:
                value.sink(("text", parsed.text))
        return parsed


class _Session:
    """每个 turn 独占的模型会话；cancel 后 model 仍可用，由调用方检查取消位。"""

    def __init__(self, model: OpenAiModel) -> None:
        self._model = model
        self._cancelled = False

    @property
    def model(self) -> Model:
        return self._model

    def cancel(self) -> None:
        """置取消位（进行中的请求由后端/调用方观察）。"""
        self._cancelled = True

    def close(self) -> None:
        """结束会话并置取消位。"""
        self._cancelled = True


class _Factory:
    def __init__(self, backend: ModelBackend) -> None:
        self._backend = backend

    def create(self, config: RequestConfig) -> types.ModelSession:
        """按 turn 配置创建会话：模型名来自 RequestConfig。"""
        return _Session(OpenAiModel(OpenAiConfig(model=config.model or "", backend=self._backend), config))


def factory(backend: ModelBackend) -> types.ModelFactory:
    """返回 ModelFactory：按 turn 的 RequestConfig 创建模型会话。"""
    return _Factory(backend)
