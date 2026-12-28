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
    "The `goal` tool opens and closes the work: begin once with `goal(action=\"set\", title=...)` for the "
    "session's target, move through the sub-tasks with `goal(action=\"focus_next\", title=...)`, and close with "
    "`goal(action=\"done\")`. "
    "Each focus has a budget of tool calls. When the budget runs out, call "
    "`goal(action=\"focus_next\", title=...)` for the next sub-task, or extend the current focus once with "
    "`goal(action=\"focus_extend\", count=...)`. "
    "Write the final report in the same response that calls `goal(action=\"done\")` — the report and the call "
    "go together. Do not send the report earlier on its own, and do not call `done` and reply after it. That "
    "response carries exactly one tool call, `goal(action=\"done\")`, and you do this each time — even for a "
    "plain conversational reply with no task. Text alone never closes the work. "
    "If you already wrote the report in an earlier response, call `goal(action=\"done\")` with no extra text."
)

# 最近一次压缩后追加的一行（一次性事实，不加 system prompt 分支）。
HISTORY_COMPACTED_NOTE = (
    "Older history has been compacted. The full conversation stays in the session store, so use the "
    "`session_history` tool to look entries up by `seq` when needed."
)


def goal_reminder(
    records: Sequence[Record],
    *,
    budget_tools: int,
    extend_tools: int,
    interval: int = 12,
    target_line: str = "",
    recent_focuses: Sequence[str] = (),
) -> str | None:
    """goal/focus 条件提醒：还没调用过 goal、或距上次 goal 调用已过 interval 个工具调用时返回一段。

    返回 None 表示不需要提醒（刚调过 goal）。提醒文本说明机制与数值（预算多少、能延多少）；
    `target_line` 是主线目标一行，`recent_focuses` 是最近 20 个焦点的一行式文本（只有状态+标题，
    不含工具调用与思考）。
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
        "Work tracking with the `goal` tool: call `goal(action=\"set\", title=...)` for the main objective, then "
        "`goal(action=\"focus_next\", title=...)` for the current sub-task. "
        f"Each focus has a budget of {budget_tools} tool calls, and one `focus_extend` may add up to "
        f"{extend_tools} more. "
        "When the task is done, close with `goal(action=\"done\")` and the final report in the same response."
    )
    if target_line:
        text += f"\n{target_line}"
    if recent_focuses:
        text += "\nRecent focuses, newest last:\n" + "\n".join(f"- {line}" for line in recent_focuses)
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
