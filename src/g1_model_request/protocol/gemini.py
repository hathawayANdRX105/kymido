"""Gemini API 协议：generateContent 请求/响应与 SSE 流 ⇄ IR。

Gemini 的线上形状要点：
- 消息在 `contents`，角色只有 `user` / `model`；系统提示在顶层 `systemInstruction`；
- 生成参数在 `generationConfig`（`maxOutputTokens` / `temperature`）；
- 工具声明在顶层 `tools[].functionDeclarations[]`（`parameters` 是 JSON Schema）；
- `functionCall.args` 是完整对象，工具结果 `functionResponse` 放在 user 一侧；
- 模型名在 URL 路径里，请求体不带 model；
- `finishReason` 是大写枚举（STOP / MAX_TOKENS / SAFETY ...），用量在 `usageMetadata`。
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

_KNOWN_REQUEST_KEYS = frozenset({"contents", "systemInstruction", "tools", "generationConfig", "stream", "model"})

# 跨协议转码时，IR 的 extra 里可能带着其他协议的字段；Gemini 的 JSON API 对未知顶层
# 字段直接 400，所以只带回 Gemini 自己认识的顶层字段。
_GEMINI_EXTRA_KEYS = frozenset({"cachedContent", "safetySettings", "toolConfig"})

# 其他协议的采样参数 → Gemini generationConfig 字段。
_SAMPLING_TO_GEMINI: dict[str, str] = {
    "top_p": "topP",
    "top_k": "topK",
    "stop": "stopSequences",
    "n": "candidateCount",
    "seed": "seed",
    "presence_penalty": "presencePenalty",
    "frequency_penalty": "frequencyPenalty",
}

# Gemini finishReason（大写枚举）→ IR 统一词汇。
_FINISH_FROM_GEMINI: dict[str, str] = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "MALFORMED_FUNCTION_CALL": "tool_calls",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "LANGUAGE": "content_filter",
    "BLOCKLIST": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "SPII": "content_filter",
}

# IR 统一词汇 → Gemini finishReason。
_FINISH_TO_GEMINI: dict[str, str] = {
    "stop": "STOP",
    "tool_calls": "STOP",
    "length": "MAX_TOKENS",
    "content_filter": "SAFETY",
}


class GeminiError(ValueError):
    """gemini 请求/响应形状非法。"""


def _loads(body: bytes) -> dict[str, Any]:
    try:
        value = json.loads(body.decode("utf-8", "replace"))
    except ValueError as exc:
        raise GeminiError("invalid json body") from exc
    if not isinstance(value, dict):
        raise GeminiError("body must be a JSON object")
    return value


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _number(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _text_of(parts: object) -> str:
    """parts 数组里的文本（含 thought 标记的也拼在一起，仅用于系统提示/通用文本）。"""
    if not isinstance(parts, list):
        return ""
    out: list[str] = []
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            out.append(part["text"])
    return "".join(out)


def _system_text(raw: object) -> str:
    """systemInstruction 可以是 `{parts: [{text}]}` 或直接是字符串。"""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, dict):
        return _text_of(raw.get("parts"))
    return ""


def _arguments_text(raw: object) -> str:
    """把 Gemini 的对象型 args 序列化成 IR 的 JSON 文本。"""
    if raw is None:
        return "{}"
    return json.dumps(raw, ensure_ascii=False, separators=(",", ":"))


def _parse_arguments(text: str) -> dict[str, Any]:
    """IR 的 JSON 文本参数 → Gemini 的对象型 args；畸形退化为空对象。"""
    try:
        parsed = json.loads(text or "{}")
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _call_id(name: str, index: int) -> str:
    """Gemini 没有调用 id：优先用函数名合成，缺名字时退回序号。"""
    return f"gemini_call_{name}" if name else f"gemini_call_{index}"


def _decode_parts(parts: object) -> tuple[list[str], list[str], list[ToolCallIR]]:
    """parts 数组 → (正文, 思维链, 工具调用)。"""
    texts: list[str] = []
    reasonings: list[str] = []
    calls: list[ToolCallIR] = []
    if not isinstance(parts, list):
        return texts, reasonings, calls
    for index, part in enumerate(parts):
        if not isinstance(part, dict):
            continue
        text = part.get("text")
        if isinstance(text, str):
            if part.get("thought") is True:
                reasonings.append(text)
            else:
                texts.append(text)
            continue
        function_call = part.get("functionCall")
        if isinstance(function_call, dict):
            name = function_call.get("name") if isinstance(function_call.get("name"), str) else ""
            calls.append(ToolCallIR(_call_id(name, index), name, _arguments_text(function_call.get("args"))))
    return texts, reasonings, calls


def _decode_function_response(function_response: dict[str, Any]) -> MessageIR:
    """functionResponse → tool 消息；`{content: text}` 的响应还原为原文本。"""
    name = function_response.get("name") if isinstance(function_response.get("name"), str) else "unknown"
    raw = function_response.get("response")
    if isinstance(raw, dict):
        inner = raw.get("content")
        content = inner if isinstance(inner, str) and len(raw) == 1 else json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
    elif isinstance(raw, str):
        content = raw
    elif raw is None:
        content = ""
    else:
        content = json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
    return MessageIR(Role.TOOL, content, tool_call_id=f"gemini_call_{name}")


def _decode_content(item: dict[str, Any]) -> list[MessageIR]:
    """一条 content → IR 消息；functionResponse 拆成独立的 tool 消息。"""
    role = Role.ASSISTANT if item.get("role") == "model" else Role.USER
    parts = item.get("parts")
    if not isinstance(parts, list):
        return []
    texts: list[str] = []
    calls: list[ToolCallIR] = []
    out: list[MessageIR] = []

    def flush() -> None:
        if texts or calls:
            out.append(MessageIR(role, "".join(texts), tuple(calls)))
            texts.clear()
            calls.clear()

    for index, part in enumerate(parts):
        if not isinstance(part, dict):
            continue
        function_response = part.get("functionResponse")
        if isinstance(function_response, dict):
            flush()
            out.append(_decode_function_response(function_response))
            continue
        text = part.get("text")
        if isinstance(text, str):
            texts.append(text)
            continue
        function_call = part.get("functionCall")
        if isinstance(function_call, dict):
            name = function_call.get("name") if isinstance(function_call.get("name"), str) else ""
            calls.append(ToolCallIR(_call_id(name, index), name, _arguments_text(function_call.get("args"))))
    flush()
    return out


def _decode_tools(raw: object) -> tuple[ToolSpecIR, ...]:
    """顶层 tools[].functionDeclarations[] → ToolSpecIR。"""
    if not isinstance(raw, list):
        return ()
    specs: list[ToolSpecIR] = []
    for group in raw:
        if not isinstance(group, dict):
            continue
        declarations = group.get("functionDeclarations")
        if not isinstance(declarations, list):
            continue
        for declaration in declarations:
            if not isinstance(declaration, dict):
                continue
            name = declaration.get("name")
            if not isinstance(name, str) or not name:
                continue
            description = declaration.get("description")
            parameters = declaration.get("parameters")
            specs.append(
                ToolSpecIR(
                    name=name,
                    description=description if isinstance(description, str) else "",
                    parameters=parameters if isinstance(parameters, dict) else {},
                )
            )
    return tuple(specs)


def _finish_from_gemini(raw: object) -> str | None:
    """Gemini 的大写 finishReason → IR 统一词汇；未知值小写后原样保留。"""
    if not isinstance(raw, str) or not raw:
        return None
    known = _FINISH_FROM_GEMINI.get(raw.upper())
    if known is not None:
        return known
    return canonical_finish(raw.lower())


def _finish_to_gemini(reason: str | None) -> str:
    """IR finish_reason → Gemini 的 finishReason。"""
    if reason is None:
        return "STOP"
    known = _FINISH_TO_GEMINI.get(reason)
    if known is not None:
        return known
    return reason.upper()


def _resolve_finish(finish: str | None, has_calls: bool) -> str:
    """终态为 stop 或缺失且有工具调用时归为 tool_calls；其余终态保持上游语义。"""
    if has_calls and finish in (None, "stop"):
        return "tool_calls"
    if finish is None:
        return "stop"
    return finish


def _decode_usage(raw: object) -> UsageIR | None:
    """usageMetadata → UsageIR；思考 token 计入 completion。"""
    if not isinstance(raw, dict):
        return None
    thoughts = _int(raw.get("thoughtsTokenCount"))
    prompt = _int(raw.get("promptTokenCount"))
    completion = _int(raw.get("candidatesTokenCount")) + thoughts
    total = _int(raw.get("totalTokenCount")) or (prompt + completion)
    return UsageIR(
        prompt_tokens=prompt,
        completion_tokens=completion,
        cached_tokens=_int(raw.get("cachedContentTokenCount")),
        total_tokens=total,
    )


def _encode_usage(usage: UsageIR) -> dict[str, int]:
    return {
        "promptTokenCount": usage.prompt_tokens,
        "candidatesTokenCount": usage.completion_tokens,
        "totalTokenCount": usage.total_tokens or (usage.prompt_tokens + usage.completion_tokens),
        "cachedContentTokenCount": usage.cached_tokens,
    }


def _encode_tool_response(content: str) -> dict[str, str]:
    """工具结果编码成 Gemini 的 functionResponse.response（对象）。"""
    return {"content": content}


def _encode_contents(messages: tuple[MessageIR, ...]) -> list[dict[str, Any]]:
    """IR 消息 → Gemini contents；工具名按调用 id 回填到 functionResponse。"""
    names: dict[str, str] = {}
    out: list[dict[str, Any]] = []
    for message in messages:
        match message.role:
            case Role.SYSTEM:
                continue
            case Role.TOOL:
                call_id = message.tool_call_id or ""
                name = names.get(call_id) or call_id or "unknown"
                out.append(
                    {
                        "role": "user",
                        "parts": [{"functionResponse": {"name": name, "response": _encode_tool_response(message.content)}}],
                    }
                )
            case Role.ASSISTANT | Role.USER:
                parts: list[dict[str, Any]] = []
                if message.content or not message.tool_calls:
                    parts.append({"text": message.content})
                for call in message.tool_calls:
                    names[call.id] = call.name
                    parts.append({"functionCall": {"name": call.name, "args": _parse_arguments(call.arguments)}})
                out.append({"role": "model" if message.role is Role.ASSISTANT else "user", "parts": parts})
    return out


class GeminiCodec:
    """Gemini generateContent 的双向 codec。"""

    protocol = Protocol.GEMINI

    def decode_request(self, body: bytes) -> RequestIR:
        """解码 generateContent 请求体；模型名不在体内，留给 URL 路径。"""
        root = _loads(body)
        contents = root.get("contents")
        if not isinstance(contents, list):
            raise GeminiError("contents must be an array")
        messages: list[MessageIR] = []
        for item in contents:
            if not isinstance(item, dict):
                raise GeminiError("invalid content")
            messages.extend(_decode_content(item))
        generation = root.get("generationConfig")
        config = generation if isinstance(generation, dict) else {}
        extra = {key: value for key, value in root.items() if key not in _KNOWN_REQUEST_KEYS}
        generation_extra = {key: value for key, value in config.items() if key not in ("maxOutputTokens", "temperature")}
        if generation_extra:
            extra["generationConfig"] = generation_extra
        model = root.get("model")
        return RequestIR(
            model=model if isinstance(model, str) else "",
            system=_system_text(root.get("systemInstruction")),
            messages=tuple(messages),
            tools=_decode_tools(root.get("tools")),
            max_tokens=_int(config.get("maxOutputTokens")) or None,
            temperature=_number(config.get("temperature")),
            tool_choice=None,
            stream=bool(root.get("stream", False)),
            extra=extra,
        )

    def encode_request(self, ir: RequestIR) -> bytes:
        """把 IR 编码成 generateContent 请求体；模型名由调用方放进 URL。"""
        extra = dict(ir.extra)
        generation_extra = extra.pop("generationConfig", None)
        body: dict[str, Any] = {"contents": _encode_contents(ir.messages)}
        if ir.system:
            body["systemInstruction"] = {"parts": [{"text": ir.system}]}
        if ir.tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {"name": spec.name, "description": spec.description, "parameters": spec.parameters}
                        for spec in ir.tools
                    ]
                }
            ]
        generation_config: dict[str, Any] = dict(generation_extra) if isinstance(generation_extra, dict) else {}
        for source, target in _SAMPLING_TO_GEMINI.items():
            if source in extra:
                generation_config[target] = extra.pop(source)
        if ir.max_tokens is not None:
            generation_config["maxOutputTokens"] = ir.max_tokens
        if ir.temperature is not None:
            generation_config["temperature"] = ir.temperature
        if generation_config:
            body["generationConfig"] = generation_config
        body.update({key: value for key, value in extra.items() if key in _GEMINI_EXTRA_KEYS})
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_response(self, body: bytes) -> ResponseIR:
        """解码非流式 generateContent 响应。"""
        root = _loads(body)
        candidates = root.get("candidates")
        if not (isinstance(candidates, list) and candidates and isinstance(candidates[0], dict)):
            raise GeminiError("missing candidates")
        candidate = candidates[0]
        content = candidate.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        texts, reasonings, calls = _decode_parts(parts)
        finish = _resolve_finish(_finish_from_gemini(candidate.get("finishReason")), bool(calls))
        return ResponseIR(
            text="".join(texts),
            reasoning="".join(reasonings) if reasonings else None,
            tool_calls=tuple(calls),
            finish_reason=finish,
            usage=_decode_usage(root.get("usageMetadata")),
        )

    def encode_response(self, ir: ResponseIR) -> bytes:
        """把 IR 编码成 generateContent 响应体。"""
        parts: list[dict[str, Any]] = []
        if ir.reasoning:
            parts.append({"text": ir.reasoning, "thought": True})
        if ir.text or not ir.tool_calls:
            parts.append({"text": ir.text})
        for call in ir.tool_calls:
            parts.append({"functionCall": {"name": call.name, "args": _parse_arguments(call.arguments)}})
        body: dict[str, Any] = {
            "candidates": [
                {
                    "content": {"role": "model", "parts": parts},
                    "finishReason": _finish_to_gemini(ir.finish_reason),
                    "index": 0,
                }
            ]
        }
        if ir.usage is not None:
            body["usageMetadata"] = _encode_usage(ir.usage)
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def decode_stream_line(self, line: bytes) -> DecodedStream:
        """解码一行 SSE：同一帧里的文本、思维链、工具调用、终态与用量都按顺序产出。"""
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
        events: list[StreamEventIR] = []
        candidates = root.get("candidates")
        if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict):
            candidate = candidates[0]
            content = candidate.get("content")
            parts = content.get("parts") if isinstance(content, dict) else None
            texts, reasonings, calls = _decode_parts(parts)
            if texts:
                events.append(StreamEventIR(StreamKind.TEXT, text="".join(texts)))
            if reasonings:
                events.append(StreamEventIR(StreamKind.REASONING, text="".join(reasonings)))
            for index, call in enumerate(calls):
                events.append(StreamEventIR(StreamKind.TOOL_CALL, index=index, tool_call=call))
            finish = _finish_from_gemini(candidate.get("finishReason"))
            if finish is not None:
                events.append(StreamEventIR(StreamKind.FINISH, finish_reason="tool_calls" if calls and finish == "stop" else finish))
        usage = _decode_usage(root.get("usageMetadata"))
        if usage is not None:
            events.append(StreamEventIR(StreamKind.USAGE, usage=usage))
        if not events:
            return DecodedStream()
        return DecodedStream(events[0], following=tuple(events[1:]))

    def new_stream_encoder(self) -> GeminiStreamEncoder:
        """创建一条流的编码器。"""
        return GeminiStreamEncoder()


class GeminiStreamEncoder:
    """把 IR 流事件编码成 Gemini 的 SSE 帧；工具参数累积到可解析时整对象发出。"""

    def __init__(self) -> None:
        self._names: dict[int, str] = {}
        self._arguments: dict[int, str] = {}
        self._finished = False

    def encode(self, event: StreamEventIR) -> bytes:
        """把一条 IR 流事件编码成 Gemini SSE 帧。"""
        match event.kind:
            case StreamKind.TEXT:
                return _frame({"candidates": [{"content": {"role": "model", "parts": [{"text": event.text}]}, "index": 0}]})
            case StreamKind.REASONING:
                return _frame(
                    {"candidates": [{"content": {"role": "model", "parts": [{"text": event.text, "thought": True}]}, "index": 0}]}
                )
            case StreamKind.TOOL_CALL:
                call = event.tool_call
                if call is None:
                    return b""
                if call.name:
                    self._names[event.index] = self._names.get(event.index, "") + call.name
                arguments = self._arguments.get(event.index, "") + call.arguments
                try:
                    parsed = json.loads(arguments or "{}")
                except ValueError:
                    self._arguments[event.index] = arguments
                    return b""
                if not isinstance(parsed, dict):
                    self._arguments[event.index] = arguments
                    return b""
                self._arguments.pop(event.index, None)
                return _frame(
                    {
                        "candidates": [
                            {
                                "content": {
                                    "role": "model",
                                    "parts": [{"functionCall": {"name": self._names.get(event.index, ""), "args": parsed}}],
                                },
                                "index": 0,
                            }
                        ]
                    }
                )
            case StreamKind.FINISH:
                self._finished = True
                return _frame(
                    {
                        "candidates": [
                            {
                                "content": {"role": "model", "parts": []},
                                "finishReason": _finish_to_gemini(event.finish_reason),
                                "index": 0,
                            }
                        ]
                    }
                )
            case StreamKind.USAGE:
                return _frame(
                    {
                        "candidates": [{"content": {"role": "model", "parts": []}, "index": 0}],
                        "usageMetadata": _encode_usage(event.usage or UsageIR()),
                    }
                )

    def finish(self) -> bytes:
        """流结束：还有未发出的工具调用或没有终态帧时补发收尾帧。"""
        if self._finished:
            return b""
        self._finished = True
        parts: list[dict[str, Any]] = []
        for index in sorted(self._arguments):
            parts.append(
                {"functionCall": {"name": self._names.get(index, ""), "args": _parse_arguments(self._arguments[index])}}
            )
        return _frame(
            {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP", "index": 0}]}
        )


def _frame(payload: dict[str, Any]) -> bytes:
    return ("data: " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n\n").encode("utf-8")


codec = GeminiCodec()
register(codec)
