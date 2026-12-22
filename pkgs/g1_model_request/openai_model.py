"""OpenAI 兼容模型：把统一的 ModelRequest 编码成 chat 请求并解析回答。

调用方（Agent/runtime）只依赖 `g0_core.harness_types.model_contract.Model`；
本模块负责请求编码、把请求交给模型后端、解析返回的 JSON 或 SSE 字节流。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from g0_core.harness_types import model_contract as types
from g0_core.harness_types.model_contract import (
    ModelCallError,
    Request,
    RequestConfig,
    Response,
)

from . import history_messages as messages_mod
from . import sse as sse_mod
from .backend import BackendResponse, ModelBackend
from .response_parser import parse_response


@dataclass(slots=True)
class OpenAiConfig:
    """模型配置：默认模型名与模型后端引用。"""

    model: str = ""
    backend: ModelBackend | None = None


def _system_message(value: Request) -> dict[str, Any] | None:
    """系统提示与运行时提醒合并成一条 system 消息。

    部分上游的 chat template（如 Qwen）要求 system 消息只能在消息列表开头，
    发两条 system 会报 "System message must be at the beginning."。
    """
    parts = [text for text in (value.system, value.reminder) if text]
    if not parts:
        return None
    return messages_mod.message("system", "\n\n".join(parts))


def _encode_body(value: Request, model_name: str) -> bytes:
    """把一次模型请求编码为 OpenAI /chat/completions 的 JSON 请求体。"""
    messages: list[dict[str, Any]] = []
    system = _system_message(value)
    if system is not None:
        messages.append(system)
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
        parsed = parse_response(response.body)
        if value.sink is not None:
            if parsed.reasoning:
                value.sink(("reasoning", parsed.reasoning))
            if parsed.text:
                value.sink(("text", parsed.text))
        return parsed
