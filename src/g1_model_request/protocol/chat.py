"""OpenAI Chat Completions 协议：请求/响应与 SSE 流 ⇄ IR。"""

from __future__ import annotations

import json
from typing import Any

from .frames import sse_data
from .ir import (
    DecodedStream,
    canonical_finish,
    MessageIR,
    Protocol,
    RequestIR,
    ResponseIR,
    Role,
    StreamEventIR,
    StreamKind,
    ToolCallIR,
    ToolSpecIR,
    UsageIR,
)
from .registry import register


class ChatError(ValueError):
    """chat 请求/响应形状非法。"""


def _loads(body: bytes) -> dict[str, Any]:
    try:
        value = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise ChatError("invalid json body") from exc
    if not isinstance(value, dict):
        raise ChatError("body must be a JSON object")
    return value


def _content_text(content: object) -> str:
    """content 可以是字符串，也可以是 [{type:"text", text}] 分片数组。"""
    match content:
        case str() as text:
            return text
        case list() as parts:
            return "".join(
                part["text"] for part in parts if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)
            )
        case None:
            return ""
        case _:
            raise ChatError("invalid content")


def _decode_tool_calls(raw: object) -> tuple[ToolCallIR, ...]:
    match raw:
        case None:
            return ()
        case list() as items:
            calls: list[ToolCallIR] = []
            for item in items:
                match item:
                    case {"id": str() as call_id, "function": {"name": str() as name, "arguments": str() as arguments}}:
                        calls.append(ToolCallIR(call_id, name, arguments))
                    case {"id": str() as call_id, "function": {"name": str() as name}}:
                        calls.append(ToolCallIR(call_id, name))
                    case _:
                        raise ChatError("invalid tool_calls")
            return tuple(calls)
        case _:
            raise ChatError("invalid tool_calls")


def _decode_message(item: object) -> MessageIR:
    match item:
        case {"role": str() as role_text, "content": content, "tool_calls": raw_calls}:
            calls = _decode_tool_calls(raw_calls)
        case {"role": str() as role_text, "content": content, "tool_call_id": str() as call_id}:
            return MessageIR(Role.TOOL, _content_text(content), tool_call_id=call_id)
        case {"role": str() as role_text, "content": content}:
            calls = ()
            call_id = None
        case _:
            raise ChatError("invalid message")
    try:
        role = Role(role_text)
    except ValueError as exc:
        raise ChatError(f"invalid role: {role_text}") from exc
    return MessageIR(role, _content_text(content), tool_calls=calls)


def _decode_tools(raw: object) -> tuple[ToolSpecIR, ...]:
    match raw:
        case None:
            return ()
        case list() as items:
            specs: list[ToolSpecIR] = []
            for item in items:
                if not isinstance(item, dict) or item.get("type") != "function":
                    continue
                function = item.get("function")
                if not isinstance(function, dict) or not isinstance(function.get("name"), str):
                    continue
                specs.append(
                    ToolSpecIR(
                        name=function["name"],
                        description=function.get("description", "") if isinstance(function.get("description"), str) else "",
                        parameters=function.get("parameters", {}) if isinstance(function.get("parameters"), dict) else {},
                    )
                )
            return tuple(specs)
        case _:
            raise ChatError("invalid tools")


class ChatCodec:
    """OpenAI Chat Completions 的双向 codec。"""

    protocol = Protocol.CHAT

    def decode_request(self, body: bytes) -> RequestIR:
        """解码 /v1/chat/completions 请求体。"""
        root = _loads(body)
        raw_messages = root.get("messages")
        if not isinstance(raw_messages, list):
            raise ChatError("messages must be an array")
        messages = [_decode_message(item) for item in raw_messages]
        system = "\n".join(message.content for message in messages if message.role is Role.SYSTEM)
        rest = tuple(message for message in messages if message.role is not Role.SYSTEM)
        model = root.get("model")
        if not isinstance(model, str) or not model:
            raise ChatError("model required")
        extra = {
            key: value
            for key, value in root.items()
            if key not in ("model", "messages", "tools", "max_tokens", "temperature", "tool_choice", "stream")
        }
        return RequestIR(
            model=model,
            system=system,
            messages=rest,
            tools=_decode_tools(root.get("tools")),
            max_tokens=root.get("max_tokens") if isinstance(root.get("max_tokens"), int) else None,
            temperature=root.get("temperature") if isinstance(root.get("temperature"), (int, float)) else None,
            tool_choice=root.get("tool_choice") if isinstance(root.get("tool_choice"), str) else None,
            stream=bool(root.get("stream", False)),
            extra=extra,
        )

    def encode_request(self, ir: RequestIR) -> bytes:
        """把 IR 编码成 chat 请求体。"""
        messages: list[dict[str, Any]] = []
        if ir.system:
            messages.append({"role": "system", "content": ir.system})
        for message in ir.messages:
            messages.append(_encode_message(message))
        body: dict[str, Any] = {"model": ir.model, "messages": messages, **ir.extra}
        if ir.tools:
            body["tools"] = [
                {"type": "function", "function": {"name": spec.name, "description": spec.description, "parameters": spec.parameters}}
                for spec in ir.tools
            ]
        if ir.max_tokens is not None:
            body["max_tokens"] = ir.max_tokens
        if ir.temperature is not None:
            body["temperature"] = ir.temperature
        if ir.tool_choice is not None:
            body["tool_choice"] = ir.tool_choice
        if ir.stream:
            body["stream"] = True
            # 流式 chat 默认让上游在末尾带 usage（客户端显式提供 stream_options 时不覆盖）。
            body.setdefault("stream_options", {"include_usage": True})
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_response(self, body: bytes) -> ResponseIR:
        """解码非流式 chat 响应。"""
        root = _loads(body)
        choices = root.get("choices")
        if not (isinstance(choices, list) and choices and isinstance(choices[0], dict)):
            raise ChatError("missing choices")
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ChatError("missing message")
        calls = _decode_tool_calls(message.get("tool_calls"))
        reasoning = message.get("reasoning_content") or message.get("reasoning")
        usage = _decode_usage(root.get("usage"))
        return ResponseIR(
            text=_content_text(message.get("content")),
            reasoning=reasoning if isinstance(reasoning, str) and reasoning else None,
            tool_calls=calls,
            finish_reason=canonical_finish(choice.get("finish_reason") if isinstance(choice.get("finish_reason"), str) else None),
            usage=usage,
        )

    def encode_response(self, ir: ResponseIR) -> bytes:
        """把 IR 编码成 chat 响应体。"""
        message: dict[str, Any] = {"role": "assistant", "content": ir.text}
        if ir.reasoning:
            message["reasoning_content"] = ir.reasoning
        if ir.tool_calls:
            message["tool_calls"] = [
                {"id": call.id, "type": "function", "function": {"name": call.name, "arguments": call.arguments}}
                for call in ir.tool_calls
            ]
        body: dict[str, Any] = {
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": _wire_finish(ir.finish_reason, has_tools=bool(ir.tool_calls)),
                    "message": message,
                }
            ],
        }
        if ir.usage is not None:
            body["usage"] = _encode_usage(ir.usage)
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_stream_line(self, line: bytes) -> DecodedStream:
        """解码一行 SSE：`[DONE]` 表示结束，`data:` JSON 解出增量事件。"""
        data = sse_data(line)
        if data is None:
            return DecodedStream()
        if data == "[DONE]":
            return DecodedStream(done=True)
        try:
            root = json.loads(data)
        except ValueError:
            return DecodedStream()
        if not isinstance(root, dict):
            return DecodedStream()
        usage = _decode_usage(root.get("usage"))
        if usage is not None:
            return DecodedStream(StreamEventIR(StreamKind.USAGE, usage=usage))
        choices = root.get("choices")
        if not (isinstance(choices, list) and choices and isinstance(choices[0], dict)):
            return DecodedStream()
        choice = choices[0]
        reason = choice.get("finish_reason")
        if isinstance(reason, str):
            return DecodedStream(StreamEventIR(StreamKind.FINISH, finish_reason=canonical_finish(reason)))
        delta = choice.get("delta")
        if not isinstance(delta, dict):
            return DecodedStream()
        if isinstance(delta.get("content"), str) and delta["content"]:
            return DecodedStream(StreamEventIR(StreamKind.TEXT, text=delta["content"]))
        thought = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(thought, str) and thought:
            return DecodedStream(StreamEventIR(StreamKind.REASONING, text=thought))
        calls = delta.get("tool_calls")
        if isinstance(calls, list) and calls:
            item = calls[0]
            if isinstance(item, dict):
                function = item.get("function")
                name = function.get("name") if isinstance(function, dict) else None
                return DecodedStream(
                    StreamEventIR(
                        StreamKind.TOOL_CALL,
                        index=item.get("index", 0) if isinstance(item.get("index"), int) else 0,
                        tool_call=ToolCallIR(
                            str(item.get("id", "")),
                            name if isinstance(name, str) else "",
                            (function.get("arguments") if isinstance(function, dict) and isinstance(function.get("arguments"), str) else ""),
                        ),
                    )
                )
        return DecodedStream()

    def new_stream_encoder(self) -> ChatStreamEncoder:
        """创建一条流的编码器。"""
        return ChatStreamEncoder()


class ChatStreamEncoder:
    """把 IR 流事件编码成 chat 的 SSE 帧；tool_calls 按 index 累积。"""

    def __init__(self) -> None:
        self._calls: dict[int, dict[str, str]] = {}
        self._tool_indices: dict[int, int] = {}
        self._next_tool_index = 0
        self._finished_reason: str | None = None

    def _dense_tool_index(self, ir_index: int) -> int:
        """IR 索引（可能来自上游的 content/output/part 编号）→ 从 0 连续的 tool_calls index。"""
        if ir_index in self._tool_indices:
            return self._tool_indices[ir_index]
        dense = self._next_tool_index
        self._next_tool_index += 1
        self._tool_indices[ir_index] = dense
        return dense

    def encode(self, event: StreamEventIR) -> bytes:
        """把一条 IR 流事件编码成 chat SSE 帧。"""
        match event.kind:
            case StreamKind.TEXT:
                return _frame({"choices": [{"index": 0, "delta": {"content": event.text}}]})
            case StreamKind.REASONING:
                return _frame({"choices": [{"index": 0, "delta": {"reasoning_content": event.text}}]})
            case StreamKind.TOOL_CALL:
                call = event.tool_call
                if call is None:
                    return b""
                slot = self._calls.setdefault(event.index, {"id": "", "name": "", "arguments": ""})
                slot["id"] += call.id
                slot["name"] += call.name
                slot["arguments"] += call.arguments
                wire_index = self._dense_tool_index(event.index)
                return _frame(
                    {
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": wire_index,
                                            "id": call.id or None,
                                            "type": "function",
                                            "function": {"name": call.name, "arguments": call.arguments},
                                        }
                                    ]
                                },
                            }
                        ]
                    }
                )
            case StreamKind.FINISH:
                self._finished_reason = _wire_finish(event.finish_reason, has_tools=bool(self._calls))
                return _frame({"choices": [{"index": 0, "delta": {}, "finish_reason": self._finished_reason}]})
            case StreamKind.USAGE:
                return _frame({"choices": [], "usage": _encode_usage(event.usage or UsageIR())})

    def finish(self) -> bytes:
        """补发 `[DONE]` 结束帧。"""
        return b"data: [DONE]\n\n"


def _frame(payload: dict[str, Any]) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n\n").encode("utf-8")


def _wire_finish(reason: str | None, *, has_tools: bool) -> str:
    """chat 的 finish_reason 与 tool_calls 存在性保持一致：stop/缺失且有工具调用时用 tool_calls。"""
    if has_tools and reason in (None, "stop"):
        return "tool_calls"
    return reason or "stop"


def _encode_message(message: MessageIR) -> dict[str, Any]:
    if message.role is Role.TOOL:
        return {"role": "tool", "tool_call_id": message.tool_call_id or "", "content": message.content}
    obj: dict[str, Any] = {"role": message.role.value, "content": message.content}
    if message.tool_calls:
        obj["tool_calls"] = [
            {"id": call.id, "type": "function", "function": {"name": call.name, "arguments": call.arguments}}
            for call in message.tool_calls
        ]
    return obj


def _decode_usage(raw: object) -> UsageIR | None:
    if not isinstance(raw, dict):
        return None
    details = raw.get("prompt_tokens_details")
    return UsageIR(
        prompt_tokens=_int(raw.get("prompt_tokens")),
        completion_tokens=_int(raw.get("completion_tokens")),
        cached_tokens=_int(details.get("cached_tokens")) if isinstance(details, dict) else 0,
        total_tokens=_int(raw.get("total_tokens")),
    )


def _encode_usage(usage: UsageIR) -> dict[str, int]:
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
    }


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


codec = ChatCodec()
register(codec)
