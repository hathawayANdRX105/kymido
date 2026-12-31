"""完成协议：完成调用（`done`）、提示文本与纯规则函数。

完成语义：
- 完成调用只有一个：独立工具 `done`（无参数、常驻工具表，见 g1_harness_tools.done）。
  它是结束会话的显式声明：模型想停下时必须调用它，纯文本永远不算结束。
- 最终报告放在同响应正文，或写在更早的纯文本响应里由 done 定稿；turn 收尾为 completed。
- done 顺带收尾 active 的 goal/focus（没有也不报错——简单对话直接 done）。
- 连发协议纠正上限 3 次：漏调完成、混批、参数非法、纯文本未走终止协议、
  缺最终报告，达到上限收尾为 final_missing。
- 本模块只保留规则与提示文本；done 工具本身的实现在 g1_harness_tools.done。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from enum import Enum

from g0_core.harness_types.tool_contract import (
    Call,
    Tool,
)

MAX_PROTOCOL_CORRECTIONS = 3
MAX_TRANSIENT_RETRIES = 3

# 协议纠正提醒的文本不在这里：见 reminders.py（取用 prompts/reminders/*.md）。

# 完成调用的工具名。
DONE_NAME = "done"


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
    """本 turn 的工具表：原样保留（done 是常驻工具，在工具表里，不需要再注入）。

    保留这个入口是为了让 agent loop 与内部压缩会话共用同一个「组工具表」步骤，
    以后要注入控制工具时只有一个地方改。
    """
    return tuple(tools)


def is_completion_call(call: Call) -> bool:
    """一次调用是否是完成调用：`done` 工具（唯一完成调用）。"""
    return call.name == DONE_NAME


def first_completion_call(calls: Sequence[Call]) -> int | None:
    """响应里第一个完成调用（done）的下标；没有返回 None。"""
    for index, call in enumerate(calls):
        if is_completion_call(call):
            return index
    return None


def completion_arguments_ok(call: Call) -> bool:
    """完成调用的参数校验：done 无参数——空串、空对象都合法；其他一律拒绝。"""
    if not isinstance(call.arguments, str) or not call.arguments.strip():
        return True
    try:
        parsed = json.loads(call.arguments)
    except (ValueError, TypeError):
        return False
    return isinstance(parsed, dict) and not parsed
