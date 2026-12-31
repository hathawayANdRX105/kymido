"""Prompt 契约：系统提示的来源与渲染。

静态文本与动态渲染统一成一个 `render(view)` 入口，返回的文本总是 str，
调用方无需区分来源。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date

from . import registry as prompt_registry
from g0_core.harness_types.record import Record, ToolCallPart
from g0_core.harness_types.state import View

# 本文件不 import g1_harness_tools（g1 层内互相不依赖）：goal 工具名用字面量。
_GOAL_TOOL = "goal"

# 系统提示文本在本包 prompts/（key=文件路径，见 registry）；
# 下面三个是取用函数，调用时才读缓存，所以 prompt 文本改完 reload 就生效。


def _today() -> str:
    """今天的本地日期（YYYY-MM-DD），渲染进 Environment 章节。"""
    return date.today().isoformat()


def default_render(view: View) -> str:
    """默认系统提示（prompts/system/core.md）：按会话视图渲染 cwd 与今天的日期。"""
    return prompt_registry.render("system/core", cwd=view.cwd or ".", date=_today())


def default_text() -> str:
    """默认系统提示在空视图下的文本（无 cwd、今天的日期）。"""
    return default_render(View(session_id=0, turn_id=0, cwd="", records=[]))


def history_compacted_note() -> str:
    """最近一次压缩后追加的一次性事实（prompts/system/compacted.md）。"""
    return prompt_registry.text("system/compacted")


def goal_reminder(
    records: Sequence[Record],
    *,
    budget_tools: int,
    extend_tools: int,
    interval: int = 12,
    target_line: str = "",
    recent_focuses: Sequence[str] = (),
) -> str | None:
    """goal/focus 条件提醒：有进行中的工作时（active target/focus，或已发生过工具调用）才返回一段。

    纯对话不提醒：空历史或只有输入文本时返回 None（简单回答不需要 goal）。
    有 active target/focus、或 records 里已有非 goal 的工具调用时，若还没调过 goal、
    或距上次 goal 调用已过 interval 个工具调用，就返回提醒。提醒文本说明机制与数值
    （预算多少、能延多少）；`target_line` 是主线目标一行，`recent_focuses` 是最近 20 个
    焦点的一行式文本（只有状态+标题，不含工具调用与思考）。
    """
    goal_calls = 0
    tool_calls_since = 0
    work_calls = 0
    for record in records:
        part = record.part
        if not isinstance(part, ToolCallPart):
            continue
        if part.call.name == _GOAL_TOOL:
            goal_calls += 1
            tool_calls_since = 0
        else:
            tool_calls_since += 1
            work_calls += 1
    active_work = target_line.startswith("target: active") or any(" active:" in line for line in recent_focuses)
    if work_calls == 0 and not active_work:
        return None
    if goal_calls > 0 and tool_calls_since < interval:
        return None
    text = prompt_registry.render("reminders/goal_tracking", budget_tools=budget_tools, extend_tools=extend_tools)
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
    return f"{text}\n\n{history_compacted_note()}"


class PromptRenderError(Exception):
    """动态 Prompt 渲染失败。"""


@dataclass(frozen=True, slots=True)
class Prompt:
    """系统提示来源：`render_fn` 为 None 时用 `text_fn`，否则每次请求前按视图渲染。

    默认文本走 `text_fn`（缺省取 `system/core.md`）而不是直接存字符串——
    存字符串会在模块加载时钉死，prompt 文本的 reload 对它无效。
    """

    text_fn: Callable[[], str] = field(default_factory=lambda: default_text)
    render_fn: Callable[[View], str] | None = field(default_factory=lambda: default_render)

    @classmethod
    def of(cls, text: str) -> Prompt:
        """静态文本构造（自定义固定提示，不跟注册表）。"""
        return cls(text_fn=lambda: text, render_fn=None)

    @classmethod
    def default(cls) -> Prompt:
        """现行默认系统提示。"""
        return cls()

    @property
    def text(self) -> str:
        """当前默认文本（取用时读，供测试与 checkpoint 投影对比）。"""
        return self.text_fn()

    def render(self, view: View) -> str:
        """渲染系统提示；渲染函数抛出的异常原样向调用方传播。"""
        if self.render_fn is None:
            return self.text_fn()
        return self.render_fn(view)
