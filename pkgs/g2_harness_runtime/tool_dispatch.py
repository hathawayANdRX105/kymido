"""工具调度：参数校验、调用执行与结果记录（不含状态机与 turn 循环）。"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence

from g0_core.harness_types.record import Observer, Part, ToolResultPart
from g0_core.harness_types.tool_contract import Call, Env, Kind, Result, Tool


def validate_arguments(tool: Tool, arguments: str) -> str | None:
    """按工具 schema 校验必需字段的缺失与类型；合法返回 None，否则返回错误说明。"""
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return "invalid arguments: not valid JSON"
    match parsed:
        case dict() as parsed_obj:
            pass
        case _:
            return "invalid arguments: must be a JSON object"
    properties = {prop.name: prop for prop in tool.parameters.properties}
    for name in tool.parameters.required:
        if name not in parsed:
            return f'invalid arguments: missing "{name}"'
        prop = properties.get(name)
        if prop is None:
            continue
        match (prop.kind, parsed_obj[name]):
            case (Kind.STRING, str()):
                pass
            case (Kind.STRING, _):
                return f'invalid arguments: "{name}" must be string'
            case (Kind.INTEGER, int()) if not isinstance(parsed_obj[name], bool):
                pass
            case (Kind.INTEGER, _):
                return f'invalid arguments: "{name}" must be integer'
            case (Kind.BOOLEAN, bool()):
                pass
            case (Kind.BOOLEAN, _):
                return f'invalid arguments: "{name}" must be boolean'
    return None


def dispatch_tool_call(
    tools: Sequence[Tool],
    turn_id: int,
    call: Call,
    observer: Observer,
    env: Env,
    append: Callable[[int, Part], None],
) -> None:
    """执行一次工具调用并把结果（成功或失败说明）追加进会话记录。"""
    tool = next((item for item in tools if item.name == call.name), None)
    if tool is None:
        record_tool_result(append, turn_id, observer, call.id, "tool not found", True)
        return
    if observer.on_tool is not None:
        observer.on_tool(("call", call))
    message = validate_arguments(tool, call.arguments)
    if message is not None:
        record_tool_result(append, turn_id, observer, call.id, message, True)
        return
    try:
        result: Result = tool.invoke(call, env)
    except Exception as exc:  # noqa: BLE001 - 工具失败只回写结果，不中断 turn
        record_tool_result(append, turn_id, observer, call.id, f"tool failed: {exc.__class__.__name__}", True)
        return
    record_tool_result(append, turn_id, observer, result.call_id, result.output, result.failed)


def record_tool_result(
    append: Callable[[int, Part], None],
    turn_id: int,
    observer: Observer,
    call_id: str,
    output: str,
    failed: bool,
) -> None:
    result = Result(call_id, output, failed)
    if observer.on_tool is not None:
        observer.on_tool(("result", result))
    append(turn_id, ToolResultPart(result))
