"""完成协议：`complete_task` 控制工具、提示文本与纯规则函数。

完成语义：
- `complete_task` 是每个 turn 注入的唯一完成控制工具：最终报告放在同响应正文，
  或写在更早的纯文本响应里由 `complete_task` 定稿；turn 收尾为 completed。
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

SYSTEM_PROMPT = (
    "You are a helpful coding agent. The turn ends only when you call complete_task, exactly once. "
    "Put the final report in the text of that same response and call no other tool there. "
    "If you already wrote the final report in a previous message, call complete_task with no extra text."
)

COMPLETE_TASK_NAME = "complete_task"
COMPLETE_TASK_DESCRIPTION = (
    "Terminate the turn. Call this exactly once, when the task is\n"
    "finished. Write the final report in the same response's text, or\n"
    "call it with no extra text when the report was already written.\n"
    "No further model request follows this call."
)
_COMPLETE_TASK_PARAMETERS = Parameters()

MAX_PROTOCOL_CORRECTIONS = 3
MAX_TRANSIENT_RETRIES = 3

REMINDER_FINAL_MISSING = (
    "[system] The final report is missing. Write the report and call complete_task in the same response, "
    "or call complete_task now if you already wrote it."
)
REMINDER_BATCH_REJECTED = (
    "[system] complete_task must be the only tool call in its response. "
    "The mixed batch was rejected with no side effects. Call complete_task alone when the task is fully done."
)
REMINDER_EMPTY_ARGUMENTS = (
    "complete_task arguments must be an empty JSON object or omitted. Call complete_task alone with no parameters."
)
COMPLETE_ACCEPTED = "complete_task accepted: the final report was received and the turn is complete."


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


def prepare_tools(tools: Sequence[Tool]) -> tuple[Tool, ...]:
    """应用工具保持原序；同名项由固定控制定义取代，恰好注入一次。"""

    class _CompleteTask:
        name = COMPLETE_TASK_NAME
        description = COMPLETE_TASK_DESCRIPTION
        risk = Risk.READ
        parameters = _COMPLETE_TASK_PARAMETERS

        def invoke(self, call: Call, env: Env) -> Result:
            return Result(call.id, "", False)

    filtered = [tool for tool in tools if tool.name != COMPLETE_TASK_NAME]
    filtered.append(_CompleteTask())
    return tuple(filtered)


def first_completion_call(calls: Sequence[Call]) -> int | None:
    """响应里第一个 complete_task 调用的下标；没有返回 None。"""
    for index, call in enumerate(calls):
        if call.name == COMPLETE_TASK_NAME:
            return index
    return None


def is_complete_arguments(arguments: str) -> bool:
    """完成调用的参数校验：空或省略视为合法，否则必须是空 JSON 对象。"""
    if not arguments.strip():
        return True
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return False
    match parsed:
        case dict() as obj:
            return not obj
        case _:
            return False
