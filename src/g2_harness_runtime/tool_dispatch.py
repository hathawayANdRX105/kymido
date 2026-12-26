"""工具调度：参数校验、调用执行与结果记录（不含状态机与 turn 循环）。

`dispatch` 是主循环与内部压缩会话共用的单一调度入口：中间件链（洋葱模型）
先于工具执行，before 拒绝时直接失败 Result 回给模型；`dispatch_tool_call`
是主循环的落盘包装（观察者 + 会话记录）。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence

from g0_core.harness_types.record import Observer, Part, ToolResultPart
from g0_core.harness_types.tool_contract import Call, Env, Kind, Result, Tool
from g1_harness_tools.common.args import drop_omitted_optional
from .middleware.contract import CallContext, Rejected, Stage
from .middleware.loop_guard import LoopGuard
from .middleware.pipeline import default_stages, run_pipeline
from .middleware.risk_guard import RiskGuard


def _matches_kind(kind: Kind, items: Kind | None, enum_values: tuple[str, ...], value: object) -> bool:
    """JSON 值是否满足字段 schema：union 只按类型判断，array 逐项校验元素类型，enum 只约束 string。"""
    match kind:
        case Kind.STRING:
            return isinstance(value, str) and (not enum_values or value in enum_values)
        case Kind.INTEGER:
            return isinstance(value, int) and not isinstance(value, bool)
        case Kind.NUMBER:
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        case Kind.BOOLEAN:
            return isinstance(value, bool)
        case Kind.OBJECT:
            return isinstance(value, dict)
        case Kind.ARRAY:
            if not isinstance(value, list):
                return False
            if items is None:
                return True
            return all(_matches_kind(items, None, (), item) for item in value)


def clean_arguments(tool: Tool, arguments: str) -> str:
    """规范化参数：可选参数的空值（None / "" / 纯空白）删掉，按「没传」处理。

    模型常把「参数可省略」误解成传空串 ""。可选参数传了空值 → 直接忽略（走默认值）；
    必填参数的空值不动，留给 validate_arguments 报缺失。非法 JSON / 非对象原样返回。
    """
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return arguments
    if not isinstance(parsed, dict):
        return arguments
    cleaned = drop_omitted_optional(tool, parsed)
    if cleaned == parsed:
        return arguments
    return json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))


def validate_arguments(tool: Tool, arguments: str) -> str | None:
    """按工具 schema 校验必需字段的缺失与类型；合法返回 None，否则返回错误说明。

    空串/纯空白 arguments 按空对象 {} 处理（无参工具可以传 ""；缺必填字段会报 missing）。
    """
    raw = arguments if isinstance(arguments, str) else ""
    if not raw.strip():
        parsed: object = {}
    else:
        try:
            parsed = json.loads(raw)
        except ValueError:
            return "invalid arguments: not valid JSON"
    if not isinstance(parsed, dict):
        return "invalid arguments: must be a JSON object"
    parsed_obj = parsed
    properties = {prop.name: prop for prop in tool.parameters.properties}
    for name in tool.parameters.required:
        if name not in parsed:
            return f'invalid arguments: missing "{name}"'
        prop = properties.get(name)
        if prop is None:
            continue
        if not _matches_kind(prop.kind, prop.items, prop.enum_values, parsed_obj[name]):
            return f'invalid arguments: "{name}" must be {prop.kind.json_name()}'
    return None


def dispatch(
    call: Call,
    tools: Sequence[Tool],
    ctx: CallContext,
    env: Env,
    middlewares: Sequence[Stage] = (),
) -> Result:
    """单一调度入口：扁平 before-pipeline → 参数校验 → 工具执行。

    阶段链按序执行，任一阶段 Rejected 立即短路（不调工具），reason 直接作为
    失败 Result 回给模型；工具不存在 / 参数不合法 / 工具抛异常都转成失败
    Result（循环继续）。工具执行后给 LoopGuard 类阶段记账结果成败
    （observe），供下一次调用的循环检测使用。
    """
    stages = tuple(middlewares)
    outcome = run_pipeline(stages, call, ctx)
    if isinstance(outcome, Rejected):
        return Result(call_id=call.id, output=outcome.reason, failed=True)
    call = outcome
    tool = next((item for item in tools if item.name == call.name), None)
    if tool is None:
        return Result(call_id=call.id, output="tool not found", failed=True)
    call = Call(id=call.id, name=call.name, arguments=clean_arguments(tool, call.arguments))
    message = validate_arguments(tool, call.arguments)
    if message is not None:
        return Result(call_id=call.id, output=message, failed=True)
    try:
        result: Result = tool.invoke(call, env)
    except Exception as exc:  # noqa: BLE001 - 工具失败只回写结果，不中断 turn
        return Result(call_id=call.id, output=f"tool failed: {exc.__class__.__name__}", failed=True)
    for stage in stages:
        if isinstance(stage, LoopGuard):
            stage.observe(call, result)
    return result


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
    call = Call(id=call.id, name=call.name, arguments=clean_arguments(tool, call.arguments))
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
    """把一次工具结果通知观察者并追加到会话记录。"""
    result = Result(call_id, output, failed)
    if observer.on_tool is not None:
        observer.on_tool(("result", result))
    append(turn_id, ToolResultPart(result))
