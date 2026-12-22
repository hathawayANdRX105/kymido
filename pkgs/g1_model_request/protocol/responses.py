"""OpenAI Responses 协议（/v1/responses）：请求/响应与流事件 ⇄ IR。

与 Chat Completions 的关键差异：
- 系统提示是顶层 `instructions`；
- 输入是 `input`（字符串或条目数组，含 `function_call` / `function_call_output`）；
- 工具定义是扁平的 `{type: "function", name, description, parameters}`；
- 输出是 `output[]`（`message` / `function_call` / `reasoning`）；
- 流是事件生命周期（`response.created` → `output_item.added` → `*_delta` →
  `response.completed` / `response.incomplete` / `response.failed`）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .frames import sse_data
from .ir import (
    DecodedStream,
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

_KNOWN_REQUEST_KEYS = frozenset(
    {"model", "instructions", "input", "tools", "max_output_tokens", "temperature", "tool_choice", "stream"}
)


class ResponsesError(ValueError):
    """responses 请求/响应形状非法。"""


def _loads(body: bytes) -> dict[str, Any]:
    try:
        value = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise ResponsesError("invalid json body") from exc
    if not isinstance(value, dict):
        raise ResponsesError("body must be a JSON object")
    return value


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _call_id(item: dict[str, Any]) -> str:
    """`function_call` 的 call_id：键存在时以它为准，缺失时才回退到 id。"""
    if "call_id" in item:
        value = item["call_id"]
        return value if isinstance(value, str) else ""
    fallback = item.get("id")
    return fallback if isinstance(fallback, str) else ""


def _input_content_text(content: object) -> str:
    """input 消息的 content：字符串或带 text 的 part 数组。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))
    return ""


def _output_text(item: dict[str, Any]) -> str:
    """一条 message 输出条目的文本：只认 output_text / text / 未标注 type 的 part。"""
    content = item.get("content")
    if not isinstance(content, list):
        return ""
    texts: list[str] = []
    for part in content:
        if not isinstance(part, dict):
            continue
        kind = part.get("type")
        if isinstance(kind, str) and kind not in ("output_text", "text"):
            continue
        text = part.get("text")
        if isinstance(text, str):
            texts.append(text)
    return "".join(texts)


def _reasoning_text(item: dict[str, Any]) -> str:
    """reasoning 条目：优先 summary[].text，其次 content[].text。"""
    for field_name in ("summary", "content"):
        items = item.get(field_name)
        if not isinstance(items, list):
            continue
        texts = [part["text"] for part in items if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"]]
        if texts:
            return "\n".join(texts)
    return ""


def _decode_input_item(item: object) -> MessageIR | None:
    """一条 input 条目 → MessageIR；非对象返回 None。"""
    if not isinstance(item, dict):
        return None
    kind = item.get("type")
    if kind == "function_call":
        call_id = _call_id(item)
        raw_name = item.get("name")
        name = raw_name if isinstance(raw_name, str) else ""
        raw_arguments = item.get("arguments")
        arguments = raw_arguments if isinstance(raw_arguments, str) else "{}"
        return MessageIR(Role.ASSISTANT, "", tool_calls=(ToolCallIR(call_id, name, arguments),))
    if kind == "function_call_output":
        output = item.get("output")
        if isinstance(output, str):
            text = output
        elif output is None:
            text = ""
        else:
            text = json.dumps(output, ensure_ascii=False, separators=(",", ":"))
        return MessageIR(Role.TOOL, text, tool_call_id=_call_id(item))
    raw_role = item.get("role")
    match raw_role:
        case "system" | "developer":
            role = Role.SYSTEM
        case "assistant":
            role = Role.ASSISTANT
        case "tool":
            role = Role.TOOL
        case _:
            role = Role.USER
    return MessageIR(role, _input_content_text(item.get("content")))


def _decode_tools(raw: object) -> tuple[ToolSpecIR, ...]:
    if not isinstance(raw, list):
        return ()
    specs: list[ToolSpecIR] = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        description = item.get("description", "")
        parameters = item.get("parameters", {})
        specs.append(
            ToolSpecIR(
                name=item["name"],
                description=description if isinstance(description, str) else "",
                parameters=parameters if isinstance(parameters, dict) else {},
            )
        )
    return tuple(specs)


def _decode_usage(raw: object) -> UsageIR | None:
    if not isinstance(raw, dict):
        return None
    details = raw.get("input_tokens_details")
    prompt = _int(raw.get("input_tokens"))
    completion = _int(raw.get("output_tokens"))
    total = _int(raw.get("total_tokens")) or (prompt + completion)
    return UsageIR(
        prompt_tokens=prompt,
        completion_tokens=completion,
        cached_tokens=_int(details.get("cached_tokens")) if isinstance(details, dict) else 0,
        total_tokens=total,
    )


def _encode_usage(usage: UsageIR) -> dict[str, Any]:
    return {
        "input_tokens": usage.prompt_tokens,
        "output_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens or (usage.prompt_tokens + usage.completion_tokens),
        "input_tokens_details": {"cached_tokens": usage.cached_tokens},
    }


def _encode_message(message: MessageIR) -> list[dict[str, Any]]:
    """IR 消息 → 若干 Responses input 条目。

    工具结果与工具调用都是独立条目；assistant 正文、用户文本是 message 条目。
    """
    if message.role is Role.TOOL:
        return [{"type": "function_call_output", "call_id": message.tool_call_id or "", "output": message.content}]
    if message.role is Role.SYSTEM:
        return []  # system 在顶层 instructions
    items: list[dict[str, Any]] = []
    if message.content or not message.tool_calls:
        part_type = "output_text" if message.role is Role.ASSISTANT else "input_text"
        items.append(
            {
                "type": "message",
                "role": "assistant" if message.role is Role.ASSISTANT else "user",
                "content": [{"type": part_type, "text": message.content}],
            }
        )
    for call in message.tool_calls:
        items.append(
            {
                "type": "function_call",
                "call_id": call.id,
                "name": call.name,
                "arguments": call.arguments,
            }
        )
    return items


def _finish_reason_from_response(root: dict[str, Any], has_tool_calls: bool) -> str:
    if has_tool_calls:
        return "tool_calls"
    if root.get("status") == "incomplete":
        details = root.get("incomplete_details")
        reason = details.get("reason") if isinstance(details, dict) else None
        return "content_filter" if reason == "content_filter" else "length"
    return "stop"


class ResponsesCodec:
    """OpenAI Responses 协议的双向 codec。"""

    protocol = Protocol.RESPONSES

    def decode_request(self, body: bytes) -> RequestIR:
        """解码 /v1/responses 请求体。"""
        root = _loads(body)
        model = root.get("model")
        if not isinstance(model, str) or not model:
            raise ResponsesError("model required")
        raw_input = root.get("input")
        messages: list[MessageIR] = []
        match raw_input:
            case str() as text:
                messages.append(MessageIR(Role.USER, text))
            case list() as items:
                for item in items:
                    message = _decode_input_item(item)
                    if message is not None:
                        messages.append(message)
            case _:
                raise ResponsesError("input must be a string or an array")
        instructions = root.get("instructions")
        system_parts = [instructions] if isinstance(instructions, str) and instructions else []
        system_parts.extend(message.content for message in messages if message.role is Role.SYSTEM and message.content)
        rest = tuple(message for message in messages if message.role is not Role.SYSTEM)
        extra = {key: value for key, value in root.items() if key not in _KNOWN_REQUEST_KEYS}
        return RequestIR(
            model=model,
            system="\n".join(system_parts),
            messages=rest,
            tools=_decode_tools(root.get("tools")),
            max_tokens=root.get("max_output_tokens") if isinstance(root.get("max_output_tokens"), int) and not isinstance(root.get("max_output_tokens"), bool) else None,
            temperature=root.get("temperature") if isinstance(root.get("temperature"), (int, float)) and not isinstance(root.get("temperature"), bool) else None,
            tool_choice=root.get("tool_choice") if isinstance(root.get("tool_choice"), str) else None,
            stream=bool(root.get("stream", False)),
            extra=extra,
        )

    def encode_request(self, ir: RequestIR) -> bytes:
        """把 IR 编码成 /v1/responses 请求体。"""
        body: dict[str, Any] = {"model": ir.model, **ir.extra}
        if ir.system:
            body["instructions"] = ir.system
        items: list[dict[str, Any]] = []
        for message in ir.messages:
            items.extend(_encode_message(message))
        body["input"] = items
        if ir.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                }
                for spec in ir.tools
            ]
        if ir.max_tokens is not None:
            body["max_output_tokens"] = ir.max_tokens
        if ir.temperature is not None:
            body["temperature"] = ir.temperature
        if ir.tool_choice is not None:
            body["tool_choice"] = ir.tool_choice
        if ir.stream:
            body["stream"] = True
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_response(self, body: bytes) -> ResponseIR:
        """解码非流式 /v1/responses 响应。"""
        root = _loads(body)
        output = root.get("output")
        if not isinstance(output, list):
            raise ResponsesError("missing output")
        texts: list[str] = []
        reasonings: list[str] = []
        calls: list[ToolCallIR] = []
        for item in output:
            if not isinstance(item, dict):
                continue
            match item.get("type"):
                case "message":
                    texts.append(_output_text(item))
                case "reasoning":
                    reasoning = _reasoning_text(item)
                    if reasoning:
                        reasonings.append(reasoning)
                case "function_call":
                    call_id = _call_id(item)
                    name = item.get("name") if isinstance(item.get("name"), str) else ""
                    arguments = item.get("arguments") if isinstance(item.get("arguments"), str) else "{}"
                    calls.append(ToolCallIR(call_id, name, arguments))
                case _:
                    continue
        return ResponseIR(
            text="".join(texts),
            reasoning="\n".join(reasonings) if reasonings else None,
            tool_calls=tuple(calls),
            finish_reason=_finish_reason_from_response(root, bool(calls)),
            usage=_decode_usage(root.get("usage")),
        )

    def encode_response(self, ir: ResponseIR) -> bytes:
        """把 IR 编码成 /v1/responses 响应体。"""
        output: list[dict[str, Any]] = []
        if ir.reasoning:
            output.append({"type": "reasoning", "summary": [{"type": "summary_text", "text": ir.reasoning}]})
        if ir.text:
            output.append(
                {
                    "type": "message",
                    "id": "msg_local",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": ir.text, "annotations": []}],
                }
            )
        for call in ir.tool_calls:
            output.append(
                {
                    "type": "function_call",
                    "id": f"fc_{call.id}",
                    "call_id": call.id,
                    "name": call.name,
                    "arguments": call.arguments,
                    "status": "completed",
                }
            )
        status = "incomplete" if ir.finish_reason == "length" else "completed"
        body: dict[str, Any] = {
            "id": "resp_local",
            "object": "response",
            "status": status,
            "output": output,
        }
        if status == "incomplete":
            body["incomplete_details"] = {"reason": "max_output_tokens"}
        if ir.usage is not None:
            body["usage"] = _encode_usage(ir.usage)
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_stream_line(self, line: bytes) -> DecodedStream:
        """解码一行 Responses SSE 事件。"""
        data = sse_data(line)
        if data is None or not data or data == "[DONE]":
            return DecodedStream(done=data == "[DONE]")
        try:
            root = json.loads(data)
        except ValueError:
            return DecodedStream()
        if not isinstance(root, dict):
            return DecodedStream()
        kind = root.get("type")
        match kind:
            case "response.created" | "response.in_progress" | "response.output_text.done" | "response.output_item.done" | "response.content_part.added" | "response.content_part.done":
                return DecodedStream()
            case "response.output_text.delta":
                delta = root.get("delta")
                return DecodedStream(StreamEventIR(StreamKind.TEXT, text=delta if isinstance(delta, str) else ""))
            case "response.reasoning_summary_text.delta" | "response.reasoning_text.delta":
                delta = root.get("delta")
                return DecodedStream(StreamEventIR(StreamKind.REASONING, text=delta if isinstance(delta, str) else ""))
            case "response.output_item.added":
                item = root.get("item")
                if isinstance(item, dict) and item.get("type") == "function_call":
                    name = item.get("name") if isinstance(item.get("name"), str) else ""
                    return DecodedStream(
                        StreamEventIR(
                            StreamKind.TOOL_CALL,
                            index=_int(root.get("output_index")),
                            tool_call=ToolCallIR(_call_id(item), name, ""),
                        )
                    )
                return DecodedStream()
            case "response.function_call_arguments.delta":
                delta = root.get("delta")
                return DecodedStream(
                    StreamEventIR(
                        StreamKind.TOOL_CALL,
                        index=_int(root.get("output_index")),
                        tool_call=ToolCallIR("", "", delta if isinstance(delta, str) else ""),
                    )
                )
            case "response.completed" | "response.incomplete":
                response = root.get("response")
                output = response.get("output") if isinstance(response, dict) else None
                has_tools = isinstance(output, list) and any(
                    isinstance(item, dict) and item.get("type") == "function_call" for item in output
                )
                if kind == "response.incomplete":
                    details = response.get("incomplete_details") if isinstance(response, dict) else None
                    reason = details.get("reason") if isinstance(details, dict) else None
                    finish = "content_filter" if reason == "content_filter" else "length"
                elif has_tools:
                    finish = "tool_calls"
                else:
                    finish = "stop"
                usage = _decode_usage(response.get("usage")) if isinstance(response, dict) else None
                return DecodedStream(StreamEventIR(StreamKind.FINISH, finish_reason=finish, usage=usage), done=True)
            case "response.failed":
                return DecodedStream(StreamEventIR(StreamKind.FINISH, finish_reason="error"), done=True)
            case _:
                return DecodedStream()

    def new_stream_encoder(self) -> ResponsesStreamEncoder:
        """创建一条 Responses 流的编码器。"""
        return ResponsesStreamEncoder()


@dataclass(slots=True)
class _ToolState:
    item_id: str
    call_id: str
    name: str
    output_index: int
    arguments: str = ""
    opened: bool = False


def _event(name: str, payload: dict[str, Any]) -> bytes:
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n".encode("utf-8")


class ResponsesStreamEncoder:
    """把 IR 流事件编码成 Responses 生命周期事件，并自动补齐边界事件。"""

    def __init__(self) -> None:
        self._id = "resp_local"
        self._model = ""
        self._created = False
        self._text_index: int | None = None
        self._text: list[str] = []
        self._next_index = 0
        self._tools: dict[int, _ToolState] = {}
        self._usage: UsageIR | None = None
        self._finished = False

    def _snapshot(self, status: str, output: list[dict[str, Any]], *, usage: UsageIR | None = None) -> dict[str, Any]:
        response: dict[str, Any] = {
            "id": self._id,
            "object": "response",
            "created_at": 0,
            "status": status,
            "model": self._model,
            "output": output,
            "parallel_tool_calls": True,
        }
        if usage is not None:
            response["usage"] = _encode_usage(usage)
        return response

    def _ensure_created(self) -> bytes:
        if self._created:
            return b""
        self._created = True
        return _event(
            "response.created",
            {"type": "response.created", "response": self._snapshot("in_progress", [])},
        )

    def _message_item_id(self, index: int) -> str:
        return f"msg_{self._id}_{index}"

    def _ensure_text_item(self) -> bytes:
        if self._text_index is not None:
            return b""
        index = self._next_index
        self._next_index += 1
        self._text_index = index
        item_id = self._message_item_id(index)
        frames = self._ensure_created()
        frames += _event(
            "response.output_item.added",
            {
                "type": "response.output_item.added",
                "output_index": index,
                "item": {
                    "type": "message",
                    "id": item_id,
                    "role": "assistant",
                    "status": "in_progress",
                    "content": [],
                },
            },
        )
        frames += _event(
            "response.content_part.added",
            {
                "type": "response.content_part.added",
                "item_id": item_id,
                "output_index": index,
                "content_index": 0,
                "part": {"type": "output_text", "text": "", "annotations": []},
            },
        )
        return frames

    def _tool_state(self, index: int, call: ToolCallIR) -> tuple[_ToolState, bytes]:
        frames = self._ensure_created()
        state = self._tools.get(index)
        if state is None:
            output_index = self._next_index
            self._next_index += 1
            state = _ToolState(
                item_id=f"fc_{self._id}_{output_index}",
                call_id=call.id,
                name=call.name,
                output_index=output_index,
            )
            self._tools[index] = state
        else:
            if call.id:
                state.call_id = call.id
            if call.name:
                state.name = call.name
        if not state.opened:
            state.opened = True
            frames += _event(
                "response.output_item.added",
                {
                    "type": "response.output_item.added",
                    "output_index": state.output_index,
                    "item": {
                        "type": "function_call",
                        "id": state.item_id,
                        "call_id": state.call_id,
                        "name": state.name,
                        "arguments": "",
                        "status": "in_progress",
                    },
                },
            )
        return state, frames

    def encode(self, event: StreamEventIR) -> bytes:
        """编码一条 IR 流事件（返回完整帧，可能为空）。"""
        match event.kind:
            case StreamKind.TEXT:
                frames = self._ensure_text_item()
                assert self._text_index is not None
                self._text.append(event.text)
                frames += _event(
                    "response.output_text.delta",
                    {
                        "type": "response.output_text.delta",
                        "item_id": self._message_item_id(self._text_index),
                        "output_index": self._text_index,
                        "content_index": 0,
                        "delta": event.text,
                    },
                )
                return frames
            case StreamKind.REASONING:
                return self._ensure_created()
            case StreamKind.TOOL_CALL:
                call = event.tool_call
                if call is None:
                    return b""
                state, frames = self._tool_state(event.index, call)
                if call.arguments:
                    state.arguments += call.arguments
                    frames += _event(
                        "response.function_call_arguments.delta",
                        {
                            "type": "response.function_call_arguments.delta",
                            "item_id": state.item_id,
                            "output_index": state.output_index,
                            "delta": call.arguments,
                        },
                    )
                return frames
            case StreamKind.FINISH:
                if self._finished:
                    return b""
                self._finished = True
                return self._complete(event.finish_reason or "stop", event.usage or self._usage)
            case StreamKind.USAGE:
                if event.usage is not None:
                    self._usage = event.usage
                return b""

    def finish(self) -> bytes:
        """流结束时若还没发终态帧，补发 response.completed。"""
        if self._finished:
            return b""
        self._finished = True
        return self._complete("stop", self._usage)

    def _complete(self, reason: str, usage: UsageIR | None) -> bytes:
        frames = self._ensure_created()
        output: list[tuple[int, dict[str, Any]]] = []
        if self._text_index is not None:
            index = self._text_index
            item_id = self._message_item_id(index)
            text = "".join(self._text)
            part = {"type": "output_text", "text": text, "annotations": []}
            frames += _event(
                "response.output_text.done",
                {
                    "type": "response.output_text.done",
                    "item_id": item_id,
                    "output_index": index,
                    "content_index": 0,
                    "text": text,
                },
            )
            frames += _event(
                "response.content_part.done",
                {
                    "type": "response.content_part.done",
                    "item_id": item_id,
                    "output_index": index,
                    "content_index": 0,
                    "part": part,
                },
            )
            item = {
                "type": "message",
                "id": item_id,
                "role": "assistant",
                "status": "completed",
                "content": [part],
            }
            frames += _event(
                "response.output_item.done",
                {"type": "response.output_item.done", "output_index": index, "item": item},
            )
            output.append((index, item))
        for index in sorted(self._tools):
            state = self._tools[index]
            if not state.opened:
                continue
            item = {
                "type": "function_call",
                "id": state.item_id,
                "call_id": state.call_id,
                "name": state.name,
                "arguments": state.arguments,
                "status": "completed",
            }
            frames += _event(
                "response.function_call_arguments.done",
                {
                    "type": "response.function_call_arguments.done",
                    "item_id": state.item_id,
                    "output_index": index,
                    "name": state.name,
                    "arguments": state.arguments,
                },
            )
            frames += _event(
                "response.output_item.done",
                {"type": "response.output_item.done", "output_index": index, "item": item},
            )
            output.append((index, item))
        ordered = [item for _, item in sorted(output, key=lambda pair: pair[0])]
        if reason == "error":
            event_type = "response.failed"
            response_obj: dict[str, Any] = {
                "id": self._id,
                "status": "failed",
                "error": {"code": "server_error", "message": "responses stream failed"},
            }
        else:
            truncated = reason == "length"
            event_type = "response.incomplete" if truncated else "response.completed"
            response_obj = self._snapshot("incomplete" if truncated else "completed", ordered, usage=usage)
            if truncated:
                response_obj["incomplete_details"] = {"reason": "max_output_tokens"}
        frames += _event(event_type, {"type": event_type, "response": response_obj})
        return frames


codec = ResponsesCodec()
register(codec)
