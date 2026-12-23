"""Anthropic Messages 协议：请求/响应与流事件 ⇄ IR。

与 chat 的差异：system 是顶层字段；内容用 blocks（text / tool_use / tool_result）；
max_tokens 必填；流式事件带 event 名（message_start、content_block_delta、message_stop）。
"""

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

ANTHROPIC_VERSION = "2023-06-01"


class MessagesError(ValueError):
    """messages 请求/响应形状非法。"""


def _loads(body: bytes) -> dict[str, Any]:
    try:
        value = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise MessagesError("invalid json body") from exc
    if not isinstance(value, dict):
        raise MessagesError("body must be a JSON object")
    return value


def _blocks(content: object) -> list[dict[str, Any]]:
    """content 可以是字符串或 block 数组；统一成 block 列表。"""
    match content:
        case str() as text:
            return [{"type": "text", "text": text}]
        case list() as items:
            return [item for item in items if isinstance(item, dict)]
        case _:
            raise MessagesError("invalid content")


def _decode_user_blocks(blocks: list[dict[str, Any]]) -> list[MessageIR]:
    """user 消息里的 text 与 tool_result 分别映射成 user / tool 消息。"""
    out: list[MessageIR] = []
    for block in blocks:
        match block:
            case {"type": "text", "text": str() as text}:
                out.append(MessageIR(Role.USER, text))
            case {"type": "tool_result", "tool_use_id": str() as call_id, "content": content}:
                out.append(MessageIR(Role.TOOL, _tool_result_text(content), tool_call_id=call_id))
            case _:
                continue
    return out


def _tool_result_text(content: object) -> str:
    match content:
        case str() as text:
            return text
        case list() as items:
            return "".join(item["text"] for item in items if isinstance(item, dict) and isinstance(item.get("text"), str))
        case _:
            return ""


def _decode_assistant_blocks(blocks: list[dict[str, Any]]) -> MessageIR:
    """assistant 消息里的 text 与 tool_use 合并成一条消息。"""
    texts: list[str] = []
    calls: list[ToolCallIR] = []
    for block in blocks:
        match block:
            case {"type": "text", "text": str() as text}:
                texts.append(text)
            case {"type": "tool_use", "id": str() as call_id, "name": str() as name, "input": input_value}:
                calls.append(ToolCallIR(call_id, name, json.dumps(input_value, ensure_ascii=False, separators=(",", ":"))))
            case _:
                continue
    return MessageIR(Role.ASSISTANT, "".join(texts), tuple(calls))


class MessagesCodec:
    """Anthropic Messages 的双向 codec。"""

    protocol = Protocol.MESSAGES

    def decode_request(self, body: bytes) -> RequestIR:
        """解码 /v1/messages 请求体。"""
        root = _loads(body)
        model = root.get("model")
        if not isinstance(model, str) or not model:
            raise MessagesError("model required")
        system = root.get("system")
        system_text = system if isinstance(system, str) else _tool_result_text(system)
        raw_messages = root.get("messages")
        if not isinstance(raw_messages, list):
            raise MessagesError("messages must be an array")
        messages: list[MessageIR] = []
        for item in raw_messages:
            match item:
                case {"role": "user", "content": content}:
                    messages.extend(_decode_user_blocks(_blocks(content)))
                case {"role": "assistant", "content": content}:
                    messages.append(_decode_assistant_blocks(_blocks(content)))
                case _:
                    raise MessagesError("invalid message")
        tools = tuple(
            ToolSpecIR(
                name=item["name"],
                description=item.get("description", "") if isinstance(item.get("description"), str) else "",
                parameters=item.get("input_schema", {}) if isinstance(item.get("input_schema"), dict) else {},
            )
            for item in (root.get("tools") or [])
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        )
        extra = {
            key: value
            for key, value in root.items()
            if key not in ("model", "system", "messages", "tools", "max_tokens", "temperature", "tool_choice", "stream")
        }
        return RequestIR(
            model=model,
            system=system_text,
            messages=tuple(messages),
            tools=tools,
            max_tokens=root.get("max_tokens") if isinstance(root.get("max_tokens"), int) else None,
            temperature=root.get("temperature") if isinstance(root.get("temperature"), (int, float)) else None,
            tool_choice=_tool_choice(root.get("tool_choice")),
            stream=bool(root.get("stream", False)),
            extra=extra,
        )

    def encode_request(self, ir: RequestIR) -> bytes:
        """把 IR 编码成 messages 请求体。"""
        body: dict[str, Any] = {"model": ir.model, "max_tokens": ir.max_tokens if ir.max_tokens is not None else 4096, "messages": _encode_messages(ir.messages)}
        if ir.system:
            body["system"] = ir.system
        if ir.tools:
            body["tools"] = [
                {"name": spec.name, "description": spec.description, "input_schema": spec.parameters} for spec in ir.tools
            ]
        if ir.temperature is not None:
            body["temperature"] = ir.temperature
        if ir.tool_choice is not None:
            body["tool_choice"] = {"type": ir.tool_choice}
        if ir.stream:
            body["stream"] = True
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_response(self, body: bytes) -> ResponseIR:
        """解码非流式 messages 响应。"""
        root = _loads(body)
        content = root.get("content")
        if not isinstance(content, list):
            raise MessagesError("missing content")
        message = _decode_assistant_blocks([item for item in content if isinstance(item, dict)])
        usage_raw = root.get("usage")
        usage = None
        if isinstance(usage_raw, dict):
            usage = UsageIR(
                prompt_tokens=_int(usage_raw.get("input_tokens")),
                completion_tokens=_int(usage_raw.get("output_tokens")),
                cached_tokens=_int(usage_raw.get("cache_read_input_tokens")),
                total_tokens=_int(usage_raw.get("input_tokens")) + _int(usage_raw.get("output_tokens")),
            )
        stop = root.get("stop_reason")
        return ResponseIR(
            text=message.content,
            tool_calls=message.tool_calls,
            finish_reason=canonical_finish(stop if isinstance(stop, str) else None),
            usage=usage,
        )

    def encode_response(self, ir: ResponseIR) -> bytes:
        """把 IR 编码成 messages 响应体（text blocks + tool_use blocks）。"""
        content: list[dict[str, Any]] = []
        if ir.text:
            content.append({"type": "text", "text": ir.text})
        for call in ir.tool_calls:
            try:
                parsed = json.loads(call.arguments or "{}")
            except ValueError:
                parsed = {}
            content.append({"type": "tool_use", "id": call.id, "name": call.name, "input": parsed})
        stop = _stop_reason(ir.finish_reason, has_tools=bool(ir.tool_calls))
        body: dict[str, Any] = {
            "id": "msg_local",
            "type": "message",
            "role": "assistant",
            "content": content,
            "stop_reason": stop,
        }
        if ir.usage is not None:
            body["usage"] = {"input_tokens": ir.usage.prompt_tokens, "output_tokens": ir.usage.completion_tokens}
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_stream_line(self, line: bytes) -> DecodedStream:
        """解码一行 SSE：`event:` 行忽略，`data:` 行按事件类型产出 IR。"""
        data = sse_data(line)
        if data is None:
            return DecodedStream()
        if not data:
            return DecodedStream()
        if data == "[DONE]":
            return DecodedStream(done=True)
        try:
            root = json.loads(data)
        except ValueError:
            return DecodedStream()
        if not isinstance(root, dict):
            return DecodedStream()
        match root.get("type"):
            case "message_start":
                usage = root.get("message", {}).get("usage") if isinstance(root.get("message"), dict) else None
                if isinstance(usage, dict):
                    return DecodedStream(StreamEventIR(StreamKind.USAGE, usage=UsageIR(_int(usage.get("input_tokens")), 0)))
                return DecodedStream()
            case "content_block_start":
                block = root.get("content_block")
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    return DecodedStream(
                        StreamEventIR(
                            StreamKind.TOOL_CALL,
                            index=_int(root.get("index")),
                            tool_call=ToolCallIR(str(block.get("id", "")), str(block.get("name", "")), ""),
                        )
                    )
                return DecodedStream()
            case "content_block_delta":
                delta = root.get("delta")
                if isinstance(delta, dict):
                    if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                        return DecodedStream(StreamEventIR(StreamKind.TEXT, text=delta["text"]))
                    if delta.get("type") == "thinking_delta" and isinstance(delta.get("thinking"), str):
                        return DecodedStream(StreamEventIR(StreamKind.REASONING, text=delta["thinking"]))
                    if delta.get("type") == "input_json_delta" and isinstance(delta.get("partial_json"), str):
                        return DecodedStream(StreamEventIR(StreamKind.TOOL_CALL, index=_int(root.get("index")), tool_call=ToolCallIR("", "", delta["partial_json"])))
                return DecodedStream()
            case "message_delta":
                delta = root.get("delta")
                reason = delta.get("stop_reason") if isinstance(delta, dict) else None
                if isinstance(reason, str):
                    return DecodedStream(StreamEventIR(StreamKind.FINISH, finish_reason=canonical_finish(reason)))
                usage = root.get("usage")
                if isinstance(usage, dict):
                    return DecodedStream(StreamEventIR(StreamKind.USAGE, usage=UsageIR(0, _int(usage.get("output_tokens")))))
                return DecodedStream()
            case "message_stop":
                return DecodedStream(done=True)
            case _:
                return DecodedStream()

    def new_stream_encoder(self) -> MessagesStreamEncoder:
        """创建一条 messages 流的编码器。"""
        return MessagesStreamEncoder()


class MessagesStreamEncoder:
    """把 IR 流事件编码成 messages 的 SSE 事件序列。"""

    def __init__(self) -> None:
        self._index = 0
        self._started = False
        self._block_open = False
        self._stop_reason: str | None = None

    def _start(self) -> bytes:
        if self._started:
            return b""
        self._started = True
        return _event("message_start", {"type": "message_start", "message": {"id": "msg_local", "type": "message", "role": "assistant", "content": [], "usage": {"input_tokens": 0}}})

    def _close_block(self) -> bytes:
        if not self._block_open:
            return b""
        self._block_open = False
        return _event("content_block_stop", {"type": "content_block_stop", "index": self._index})

    def _open_block(self, block: dict[str, Any]) -> bytes:
        prefix = self._close_block()
        out = prefix + _event(
            "content_block_start",
            {"type": "content_block_start", "index": self._index, "content_block": block},
        )
        self._block_open = True
        return out

    def encode(self, event: StreamEventIR) -> bytes:
        """把一条 IR 流事件编码成 messages SSE 事件。"""
        start = self._start()
        match event.kind:
            case StreamKind.TEXT:
                prefix = start + (self._open_block({"type": "text", "text": ""}) if not self._block_open else b"")
                return prefix + _event(
                    "content_block_delta",
                    {"type": "content_block_delta", "index": self._index, "delta": {"type": "text_delta", "text": event.text}},
                )
            case StreamKind.REASONING:
                prefix = start + (self._open_block({"type": "thinking", "thinking": ""}) if not self._block_open else b"")
                return prefix + _event(
                    "content_block_delta",
                    {"type": "content_block_delta", "index": self._index, "delta": {"type": "thinking_delta", "thinking": event.text}},
                )
            case StreamKind.TOOL_CALL:
                call = event.tool_call
                if call is None:
                    return start
                out = start
                if call.name:
                    out += self._open_block({"type": "tool_use", "id": call.id, "name": call.name, "input": {}})
                    self._index += 1
                if call.arguments:
                    out += _event(
                        "content_block_delta",
                        {"type": "content_block_delta", "index": max(0, self._index - 1), "delta": {"type": "input_json_delta", "partial_json": call.arguments}},
                    )
                return out
            case StreamKind.FINISH:
                self._stop_reason = event.finish_reason
                return start + self._close_block()
            case StreamKind.USAGE:
                usage = event.usage
                if usage is None:
                    return start
                return _event(
                    "message_delta",
                    {"type": "message_delta", "delta": {"stop_reason": self._stop_reason or "end_turn"}, "usage": {"output_tokens": usage.completion_tokens}},
                )

    def finish(self) -> bytes:
        """关闭打开的内容块并补发 `message_stop`。"""
        return self._close_block() + _event("message_stop", {"type": "message_stop"})


def _event(name: str, payload: dict[str, Any]) -> bytes:
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n".encode("utf-8")


def _encode_messages(messages: tuple[MessageIR, ...]) -> list[dict[str, Any]]:
    """IR 消息 → messages 的 role + blocks；连续 tool 结果合并进同一 user 消息。"""
    out: list[dict[str, Any]] = []
    for message in messages:
        match message.role:
            case Role.USER:
                out.append({"role": "user", "content": [{"type": "text", "text": message.content}]})
            case Role.TOOL:
                block = {"type": "tool_result", "tool_use_id": message.tool_call_id or "", "content": message.content}
                if out and out[-1]["role"] == "user":
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            case Role.ASSISTANT:
                blocks: list[dict[str, Any]] = []
                if message.content:
                    blocks.append({"type": "text", "text": message.content})
                for call in message.tool_calls:
                    try:
                        parsed = json.loads(call.arguments or "{}")
                    except ValueError:
                        parsed = {}
                    blocks.append({"type": "tool_use", "id": call.id, "name": call.name, "input": parsed})
                out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": ""}]})
            case Role.SYSTEM:
                continue  # system 在顶层字段
    return out


def _tool_choice(raw: object) -> str | None:
    match raw:
        case {"type": str() as kind}:
            return kind
        case str() as kind:
            return kind
        case _:
            return None


def _stop_reason(finish: str | None, *, has_tools: bool) -> str:
    if finish in ("stop", None):
        return "tool_use" if has_tools else "end_turn"
    if finish == "length":
        return "max_tokens"
    return finish


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


codec = MessagesCodec()
register(codec)
