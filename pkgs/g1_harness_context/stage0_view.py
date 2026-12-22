"""Stage 0 视图层：把检查点与阶段改写规则落到 OpenAI messages。

`messages.append_history`（发送路径）只调用本文件的函数，不直接碰 S1/S2 的
实现；records 一律不改。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from g0_core.harness_types.context_options import ViewPlan
from g0_core.harness_types.record import Record, ToolResultPart

from . import stage0_checkpoint as checkpoint
from . import stage1_budget_reduce as s1
from . import stage2_snip as s2


def add_summary_prefix(messages: list[dict[str, Any]], history: Sequence[Record]) -> None:
    """把最后一条检查点写成一条 user 消息，放在消息列表最前面；没有检查点什么都不做。"""
    summary = checkpoint.last_summary(history)
    if summary is None:
        return
    messages.append({"role": "user", "content": f"[context summary]\n{summary.text}"})


def summary_boundary(history: Sequence[Record]) -> int | None:
    """检查点边界：`id <= until` 的记录不再进消息；没有检查点时返回 None。"""
    summary = checkpoint.last_summary(history)
    return summary.until if summary is not None else None


def view_tool_result(history: Sequence[Record], plan: ViewPlan, index: int) -> str | None:
    """发送视图：对 `history[index]` 的 tool_result 输出做改写；None = 用原文。

    优先级：S2（snip，替换为 stub）先于 S1（truncate）。当前 turn（最后一条
    input 起）内的输出永不改写：可能正是模型下一步要用的。
    """
    if index >= checkpoint.current_turn_start(history):
        return None
    match history[index].part:
        case ToolResultPart(result):
            if plan.snip:
                stub = s2.stub(history, index)
                if stub is not None:
                    return stub
            if plan.budget_reduce:
                return s1.trimmed(result.output)
            return None
        case _:
            return None
