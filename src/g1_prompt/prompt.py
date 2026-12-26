"""Prompt 契约：系统提示的来源与渲染。

静态文本与动态渲染统一成一个 `render(view)` 入口，返回的文本总是 str，
调用方无需区分来源。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from g0_core.harness_types.record import Record, ToolCallPart
from g1_state import View

# 本文件不 import g1_harness_tools（g1 层内互相不依赖）：goal 工具名用字面量。
_GOAL_TOOL = "goal"

DEFAULT_TEXT = (
    "You are a helpful coding agent. "
    "Track your work with the goal tool: call goal(action=\"create\", type=\"target\", title=...) once for the "
    "session's target, then goal(action=\"create\", type=\"focus\", title=...) for each sub-task; when a sub-task "
    "is done call goal(action=\"finish\", type=\"focus\"). A focus has a budget of tool calls (given in the note "
    "below); when it is used up, finish it and create the next focus, or extend it once. "
    "The turn ends only when you call the completion call (goal action=\"finish\" type=\"target\", or complete_task "
    "if the goal tool is not available), exactly once. Put the final report in the text of that same response and "
    "call no other tool there. If you already wrote the final report in a previous message, call the "
    "completion call with no extra text."
)

# 最近一次压缩后追加的一行（一次性事实，不加 system prompt 分支）。
HISTORY_COMPACTED_NOTE = (
    "[note] Older history has been compacted; the full conversation stays in the session store. "
    "Use the session_history tool to look entries up by seq when needed."
)


def goal_reminder(
    records: Sequence[Record],
    *,
    budget_tools: int,
    extend_tools: int,
    interval: int = 12,
    recent_focuses: Sequence[str] = (),
) -> str | None:
    """goal/focus 条件提醒：还没调用过 goal、或距上次 goal 调用已过 interval 个工具调用时返回一行。

    返回 None 表示不需要提醒（刚调过 goal）。提醒文本说明机制与数值（预算多少、能延多少）；
    `recent_focuses` 是最近 10 个焦点的行（来自 goal 列表），列出来供 switch/finish 选 id。
    """
    goal_calls = 0
    tool_calls_since = 0
    for record in records:
        part = record.part
        if not isinstance(part, ToolCallPart):
            continue
        if part.call.name == _GOAL_TOOL:
            goal_calls += 1
            tool_calls_since = 0
        else:
            tool_calls_since += 1
    if goal_calls > 0 and tool_calls_since < interval:
        return None
    text = (
        "[note] Work tracking (goal tool): call goal(action=\"create\", type=\"target\", title=...) for the main "
        "objective, then goal(action=\"create\", type=\"focus\", title=...) for the current sub-task. "
        f"A focus has a budget of {budget_tools} tool calls; when it runs out, finish it and create the next focus, or "
        f"goal(action=\"update\", type=\"focus\", count=...) once for up to {extend_tools} more. "
        "Call goal(action=\"finish\", type=\"target\") with the final report when the task is done."
    )
    if recent_focuses:
        text += "\nRecent focuses (newest last):\n" + "\n".join(
            f"- {line}" for line in recent_focuses
        )
    return text


def render_with_compaction_note(text: str, view: View) -> str:
    """动态渲染的默认包装：仅在最近一次压缩后追加 HISTORY_COMPACTED_NOTE。

    自带 render_fn 的调用方可以自己组合；这里给的是标准语义。
    """
    if view.last_summary() is None:
        return text
    return f"{text}\n\n{HISTORY_COMPACTED_NOTE}"


class PromptRenderError(Exception):
    """动态 Prompt 渲染失败。"""


@dataclass(frozen=True, slots=True)
class Prompt:
    """系统提示来源：`render_fn` 为 None 时使用静态文本，否则每次请求前按视图渲染。"""

    text: str = DEFAULT_TEXT
    render_fn: Callable[[View], str] | None = None

    @classmethod
    def of(cls, text: str) -> Prompt:
        """静态文本构造。"""
        return cls(text=text)

    @classmethod
    def default(cls) -> Prompt:
        """现行默认系统提示。"""
        return cls()

    def render(self, view: View) -> str:
        """渲染系统提示；渲染函数抛出的异常原样向调用方传播。"""
        if self.render_fn is None:
            return self.text
        return self.render_fn(view)
