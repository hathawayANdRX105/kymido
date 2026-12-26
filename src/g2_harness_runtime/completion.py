"""完成协议：完成调用（goal action=complete，或 complete_task 回落）、提示文本与纯规则函数。

完成语义：
- 有 goal 工具时，完成调用 = `goal(action="done")`（`complete_task` 不再注入）：
  同一语义 —— 最终报告放在同响应正文，或写在更早的纯文本响应里由完成调用定稿；
  turn 收尾为 completed。goal 工具被关掉时回落注入 `complete_task`。
- 连续协议纠正上限 3 次：漏调完成、混批、参数非法、纯文本未走终止协议、
  缺最终报告，达到上限收尾为 final_missing。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from enum import Enum

from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Parameters,
    Result,
    Risk,
    Tool,
)
from g1_prompt import DEFAULT_TEXT

SYSTEM_PROMPT = DEFAULT_TEXT

COMPLETE_TASK_NAME = "complete_task"
COMPLETE_TASK_DESCRIPTION = (
    "Terminate the turn. Call this exactly once, when the task is\n"
    "finished. Write the final report in the same response's text, or\n"
    "call it with no extra text when the report was already written.\n"
    "No further model request follows this call. Only available when the\n"
    "goal tool is disabled; otherwise call goal action=done."
)
_COMPLETE_TASK_PARAMETERS = Parameters()

MAX_PROTOCOL_CORRECTIONS = 3
MAX_TRANSIENT_RETRIES = 3

REMINDER_FINAL_MISSING = (
    "[system] The final report is missing. Write the report and call the completion call in the same response "
    "(goal action=done, or complete_task when the goal tool is unavailable), or call it now if you already wrote "
    "the report."
)
REMINDER_BATCH_REJECTED = (
    "[system] The completion call (goal action=done, or complete_task) must be the only tool call in its response. "
    "The mixed batch was rejected with no side effects. Call it alone when the task is fully done."
)
REMINDER_EMPTY_ARGUMENTS = (
    "The completion call takes no extra arguments: goal action=done is {\"action\":\"done\"} with nothing else, "
    "complete_task is {} or omitted. Call it alone."
)
COMPLETE_ACCEPTED = "complete_task accepted: the final report was received and the turn is complete."

# goal 工具的完成动作名（action 参数的值）。
GOAL_COMPLETE_ACTION = "done"


class ResponseVerdict(Enum):
    """一次模型响应在完成协议下的归类。"""

    ACCEPTED = "accepted"
    CORRECTED = "corrected"
    REJECTED = "rejected"
    HELD = "held"


def has_visible_text(text: str) -> bool:
    """报告至少要有可读字符；只有标点或空白（例如占位符 "..."）不算有效最终报告。"""
    for ch in text:
        if ch.isalnum() or ord(ch) >= 0x80:
            return True
    return False


def prepare_tools(tools: Sequence[Tool], inject_complete_task: bool = True) -> tuple[Tool, ...]:
    """应用工具保持原序；同名项由固定控制定义取代，恰好注入一次。

    inject_complete_task=False 时（有 goal 工具，完成走 goal(action="done")）
    不注入 complete_task，只过滤同名项。
    """

    class _CompleteTask:
        name = COMPLETE_TASK_NAME
        description = COMPLETE_TASK_DESCRIPTION
        risk = Risk.READ
        parameters = _COMPLETE_TASK_PARAMETERS

        def invoke(self, call: Call, env: Env) -> Result:
            """complete_task 由 Agent 拦截处理，这里不执行实际动作。"""
            return Result(call.id, "", False)

    filtered = [tool for tool in tools if tool.name != COMPLETE_TASK_NAME]
    if inject_complete_task:
        filtered.append(_CompleteTask())
    return tuple(filtered)


def _goal_call(arguments: str) -> dict[str, object] | None:
    """goal 工具调用参数（JSON 对象）；参数非法返回 None。"""
    try:
        parsed = json.loads(arguments)
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def is_completion_call(call: Call) -> bool:
    """一次调用是否是完成调用：complete_task，或 goal(action="done")。"""
    if call.name == COMPLETE_TASK_NAME:
        return True
    if call.name != "goal":
        return False
    parsed = _goal_call(call.arguments)
    return parsed is not None and parsed.get("action") == GOAL_COMPLETE_ACTION


def first_completion_call(calls: Sequence[Call]) -> int | None:
    """响应里第一个完成调用（complete_task 或 goal action=done）的下标；没有返回 None。"""
    for index, call in enumerate(calls):
        if is_completion_call(call):
            return index
    return None


def completion_arguments_ok(call: Call) -> bool:
    """完成调用的参数校验：complete_task 空或 {}；goal 必须是只有 action=done 的 JSON 对象。"""
    if call.name == COMPLETE_TASK_NAME:
        return is_complete_arguments(call.arguments)
    parsed = _goal_call(call.arguments)
    return parsed is not None and parsed == {"action": GOAL_COMPLETE_ACTION}


def is_complete_arguments(arguments: str) -> bool:
    """完成调用的参数校验：空或省略视为合法，否则必须是空 JSON 对象。"""
    if not arguments.strip():
        return True
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return False
    return isinstance(parsed, dict) and not parsed
