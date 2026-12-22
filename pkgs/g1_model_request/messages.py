"""OpenAI 兼容请求消息、工具 schema 与响应 JSON 解析。"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from g0_core.harness_types.context_options import Options
from g0_core.harness_types.model_contract import ModelCallError, Response
from g0_core.harness_types.record import (
    Assistant,
    Final,
    Input,
    Record,
    ToolCallPart,
    ToolResultPart,
)
from g0_core.harness_types.tool_contract import Call as ToolCall
from g0_core.harness_types.tool_contract import Parameters as ToolParameters
from g0_core.harness_types.tool_contract import Result as ToolResult
from g0_core.harness_types.tool_contract import Tool
from g1_harness_context import add_summary_prefix, summary_boundary, view_plan, view_tool_result


def append_history(messages: list[dict[str, Any]], history: Sequence[Record], options: Options = Options()) -> None:
    """把记录历史转成 OpenAI messages。

    同一次 assistant 响应里的 content 与多个 tool_calls 合成一条消息（否则并行
    工具调用回放不符合协议）；单独的 reasoning 记录不回传；检查点边界之前的记录
    不发；S1/S2 在这层改写旧工具输出（records 不动）。
    """
    add_summary_prefix(messages, history)
    plan = view_plan(history, options)
    boundary = summary_boundary(history)

    index = 0
    total = len(history)
    while index < total:
        record = history[index]
        if boundary is not None and record.id <= boundary:
            index += 1
            continue
        match record.part:
            case Input(text):
                messages.append(message("user", text))
            case Assistant(text) | Final(text):
                calls, cursor = _take_calls(history, index + 1)
                if text or calls:
                    messages.append(_assistant_message(text, calls))
                index = cursor
                continue
            case ToolCallPart():
                # 没有 assistant 前缀的孤立 tool_call：合并连续记录成一条消息。
                calls, cursor = _take_calls(history, index)
                messages.append(_assistant_message("", calls))
                index = cursor
                continue
            case ToolResultPart(result):
                rewritten = view_tool_result(history, plan, index)
                shown = result if rewritten is None else ToolResult(result.call_id, rewritten, result.failed)
                messages.append(_tool_result_message(shown))
            case _:
                pass
        index += 1


def _take_calls(history: Sequence[Record], start: int) -> tuple[list[ToolCall], int]:
    """从 `start` 起收集连续的 tool_call 记录，返回 (调用列表, 下一个未消费下标)。"""
    calls: list[ToolCall] = []
    cursor = start
    while cursor < len(history):
        match history[cursor].part:
            case ToolCallPart(call):
                calls.append(call)
                cursor += 1
            case _:
                break
    return calls, cursor


def build_tools(tools: Sequence[Tool]) -> list[dict[str, Any]] | None:
    """把工具定义转成 OpenAI function schema；空列表返回 None。"""
    if not tools:
        return None
    return [
        {"type": "function", "function": {"name": spec.name, "description": spec.description, "parameters": _parameters_schema(spec.parameters)}}
        for spec in tools
    ]


def _parameters_schema(parameters: ToolParameters) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {prop.name: {"type": prop.kind.json_name(), "description": prop.description} for prop in parameters.properties},
        "required": list(parameters.required),
    }


def message(role: str, content: str) -> dict[str, Any]:
    """构造一条最简单的 OpenAI chat 消息（role + content）。"""
    return {"role": role, "content": content}


def _assistant_message(text: str, calls: list[ToolCall]) -> dict[str, Any]:
    obj: dict[str, Any] = {"role": "assistant", "content": text if text else None}
    if calls:
        obj["tool_calls"] = [
            {"id": call.id, "type": "function", "function": {"name": call.name, "arguments": call.arguments}} for call in calls
        ]
    return obj


def _tool_result_message(result: ToolResult) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": result.call_id, "content": result.output}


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
