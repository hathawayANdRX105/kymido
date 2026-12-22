"""响应方向的解析：非流式 /chat/completions 响应与终态校验。"""

from __future__ import annotations

import json

from g0_core.harness_types.model_contract import ModelCallError, Response
from g0_core.harness_types.tool_contract import Call as ToolCall


def check_terminal_reason(reason: str | None) -> None:
    """终态校验：缺失 → IncompleteStream；length → Truncated；其余非法 → Failed。"""
    match reason:
        case None:
            raise ModelCallError("IncompleteStream")
        case "stop" | "tool_calls":
            return
        case "length":
            raise ModelCallError("Truncated")
        case _:
            raise ModelCallError("Failed")


def _parse_tool_calls(raw: object) -> list[ToolCall]:
    """解析 message.tool_calls；null 视为无工具调用，畸形抛 Failed。"""
    if raw is None:
        return []
    match raw:
        case list():
            calls: list[ToolCall] = []
            for item in raw:
                match item:
                    case {"id": str() as call_id, "function": {"name": str() as name, "arguments": str() as arguments}}:
                        calls.append(ToolCall(call_id, name, arguments))
                    case {"id": str() as call_id, "function": {"name": str() as name}}:
                        calls.append(ToolCall(call_id, name, "{}"))
                    case _:
                        raise ModelCallError("Failed")
            return calls
        case _:
            raise ModelCallError("Failed")


def parse_response(body: str | bytes) -> Response:
    """解析非流式 /chat/completions 响应；终态校验与流式一致。"""
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    try:
        root = json.loads(text)
    except ValueError as exc:
        raise ModelCallError("Failed") from exc
    match root:
        case {"choices": [dict() as choice, *_]}:
            pass
        case _:
            raise ModelCallError("Failed")

    reason = choice.get("finish_reason")
    reason_text = reason if isinstance(reason, str) else None
    check_terminal_reason(reason_text)
    message_obj = choice.get("message")
    if not isinstance(message_obj, dict):
        raise ModelCallError("Failed")

    content = message_obj.get("content")
    output_text = content if isinstance(content, str) else ""
    reasoning: str | None = None
    for key in ("reasoning_content", "reasoning"):
        value = message_obj.get(key)
        if isinstance(value, str) and value:
            reasoning = value
            break
    calls = _parse_tool_calls(message_obj.get("tool_calls"))
    if (reason_text == "tool_calls") != (len(calls) != 0):
        raise ModelCallError("Failed")
    return Response(text=output_text, reasoning=reasoning, tool_calls=tuple(calls))
