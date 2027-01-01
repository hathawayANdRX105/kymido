"""响应方向的解析：非流式 /chat/completions 响应与终态校验。"""

from __future__ import annotations

import json

from g0_core.harness_types.model_contract import ModelCallError, Response, Usage
from g0_core.harness_types.tool_contract import Call as ToolCall


def _uint(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def parse_usage(root: object) -> Usage | None:
    """解析 OpenAI 兼容响应里的 usage；缺失、非对象或全零返回 None。

    兼容别名：OpenAI Chat 用 prompt/completion，Responses 与部分方言用 input/output。
    全零说明上游没给真实用量，调用方应回退到估算而不是记成零消耗。
    """
    if not isinstance(root, dict):
        return None
    raw_usage = root.get("usage")
    if not isinstance(raw_usage, dict):
        return None
    prompt = _uint(raw_usage.get("prompt_tokens"))
    if prompt is None:
        prompt = _uint(raw_usage.get("input_tokens"))
    completion = _uint(raw_usage.get("completion_tokens"))
    if completion is None:
        completion = _uint(raw_usage.get("output_tokens"))
    prompt_tokens = prompt if prompt is not None else 0
    completion_tokens = completion if completion is not None else 0
    total = _uint(raw_usage.get("total_tokens"))
    total_tokens = total if total is not None else prompt_tokens + completion_tokens
    if prompt_tokens == 0 and completion_tokens == 0 and total_tokens == 0:
        return None
    return Usage(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=total_tokens)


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
    if not isinstance(raw, list):
        raise ModelCallError("Failed")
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


def parse_response(body: str | bytes) -> Response:
    """解析非流式 /chat/completions 响应；终态校验与流式一致。"""
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    try:
        root = json.loads(text)
    except ValueError as exc:
        raise ModelCallError("Failed") from exc
    if not (isinstance(root, dict) and isinstance(root.get("choices"), list) and root["choices"] and isinstance(root["choices"][0], dict)):
        raise ModelCallError("Failed")
    choice = root["choices"][0]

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
    return Response(
        text=output_text,
        reasoning=reasoning,
        tool_calls=tuple(calls),
        usage=parse_usage(root),
        finish_reason=reason_text,
    )
