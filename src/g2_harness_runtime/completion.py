"""完成协议：完成调用（`goal(action="done")`）、提示文本与纯规则函数。

完成语义：
- 完成调用只有一个：`goal(action="done")`（goal 是默认注册的常驻工具，不再有
  `complete_task`）。最终报告放在同响应正文，或写在更早的纯文本响应里由完成调用
  定稿；turn 收尾为 completed。
- 连发协议纠正上限 3 次：漏调完成、混批、参数非法、纯文本未走终止协议、
  缺最终报告，达到上限收尾为 final_missing。
- 本模块只保留规则与提示文本；goal 工具本身的实现在 g1_harness_tools.goal。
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

MAX_PROTOCOL_CORRECTIONS = 3
MAX_TRANSIENT_RETRIES = 3

REMINDER_FINAL_MISSING = (
    "The final report is missing. Write the report and call `goal(action=\"done\")` in the same response, "
    "or call it now if you already wrote the report. Text alone never finishes the work, even for a plain "
    "reply with no task."
)
REMINDER_BATCH_REJECTED = (
    "`goal(action=\"done\")` must be the only tool call in its response, and the final report goes in the same "
    "response's text. The mixed batch was rejected without side effects. Call it alone when the task is fully done."
)
REMINDER_EMPTY_ARGUMENTS = (
    "`goal(action=\"done\")` takes nothing but `action`: pass exactly {\"action\":\"done\"} and call it alone."
)
COMPLETE_ACCEPTED = "goal done accepted: the final report was received and the work is complete."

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


def prepare_tools(tools: Sequence[Tool]) -> tuple[Tool, ...]:
    """本 turn 的工具表：原样保留（完成调用 goal 已在工具表里，没有额外的控制工具要注入）。

    保留这个入口是为了让 agent loop 与内部压缩会话共用同一个「组工具表」步骤，
    以后要注入控制工具时只有一个地方改。
    """
    return tuple(tools)


def _goal_call(arguments: str) -> dict[str, object] | None:
    """goal 工具调用参数（JSON 对象）；参数非法返回 None。"""
    try:
        parsed = json.loads(arguments)
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def is_completion_call(call: Call) -> bool:
    """一次调用是否是完成调用：`goal(action="done")`（唯一完成调用）。"""
    if call.name != "goal":
        return False
    parsed = _goal_call(call.arguments)
    return parsed is not None and parsed.get("action") == GOAL_COMPLETE_ACTION


def first_completion_call(calls: Sequence[Call]) -> int | None:
    """响应里第一个完成调用（goal action=done）的下标；没有返回 None。"""
    for index, call in enumerate(calls):
        if is_completion_call(call):
            return index
    return None


def completion_arguments_ok(call: Call) -> bool:
    """完成调用的参数校验：必须是且只是 {"action":"done"}。"""
    parsed = _goal_call(call.arguments)
    return parsed is not None and parsed == {"action": GOAL_COMPLETE_ACTION}
