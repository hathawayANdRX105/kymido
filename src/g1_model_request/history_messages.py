"""请求方向的 OpenAI 兼容消息与工具 schema 组装：把记录历史转成 chat messages。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from g0_core.harness_types.context_options import Options
from g0_core.harness_types.record import (
    Assistant,
    Final,
    Input,
    Record,
    ToolCallPart,
    ToolResultPart,
)
from g0_core.harness_types.tool_contract import Call as ToolCall
from g0_core.harness_types.tool_contract import Kind as ToolKind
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
        part = history[cursor].part
        if not isinstance(part, ToolCallPart):
            break
        calls.append(part.call)
        cursor += 1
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
    properties: dict[str, Any] = {}
    for prop in parameters.properties:
        schema: dict[str, Any] = {"type": prop.kind.json_name(), "description": prop.description}
        if prop.kind is ToolKind.ARRAY and prop.items is not None:
            schema["items"] = {"type": prop.items.json_name()}
        if prop.kind is ToolKind.STRING and prop.enum_values:
            schema["enum"] = list(prop.enum_values)
        properties[prop.name] = schema
    return {"type": "object", "properties": properties, "required": list(parameters.required)}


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
