"""g1_prompt：静态/动态系统提示渲染。"""

from __future__ import annotations

import pytest

from g0_core.harness_types.record import Input, Record
from g1_prompt import Prompt, PromptRenderError, default_text
from g0_core.harness_types.state import View


def _view(records: list[Record]) -> View:
    return View(session_id=1, turn_id=1, cwd="/tmp", records=records)


def test_static_prompt_renders_text() -> None:
    """静态 Prompt 原样返回文本。"""
    assert Prompt.of("hello system").render(_view([])) == "hello system"


def test_default_prompt_renders_environment_from_view() -> None:
    """默认 Prompt 按会话视图渲染：cwd 与今天的日期来自 View，不是写死的文本。"""
    rendered = Prompt.default().render(_view([]))
    assert "Working directory: `/tmp`" in rendered
    assert "Today: " in rendered
    assert rendered != default_text()  # default_text 是空视图（cwd "."）的文本
    assert "Working directory: `.`" in Prompt().text
    assert "Working directory: `/tmp`" in Prompt().render(_view([]))


def test_dynamic_prompt_reads_view() -> None:
    """带 render_fn 的 Prompt 每次按当前 View 渲染。"""
    history = [Record(1, None, 1, Input("first")), Record(2, 1, 1, Input("second"))]
    prompt = Prompt(render_fn=lambda view: f"user:{view.last_input()}:{len(view.records)}")
    assert prompt.render(_view(history)) == "user:second:2"


def test_render_error_propagates() -> None:
    """渲染函数抛出的异常原样向调用方传播。"""

    def failing(_: View) -> str:
        raise PromptRenderError("boom")

    with pytest.raises(PromptRenderError):
        Prompt(render_fn=failing).render(_view([]))


def test_goal_reminder_only_when_goal_not_recently_used() -> None:
    """goal 条件提醒：有工作（工具调用或 active goal/focus）时才提醒；纯对话不提醒。"""
    from g0_core.harness_types.record import ToolCallPart
    from g0_core.harness_types.tool_contract import Call
    from g1_prompt import goal_reminder

    def call(call_id: str, name: str) -> ToolCallPart:
        return ToolCallPart(Call(call_id, name, "{}"))

    # 纯对话（空历史）：不提醒。
    assert goal_reminder([], budget_tools=30, extend_tools=20, interval=12) is None

    # 有工具调用但没调过 goal：提醒存在，且带预算/延长数值。
    work = [Record(1, None, 1, Input("task")), Record(2, 1, 1, call("b1", "bash"))]
    note = goal_reminder(work, budget_tools=30, extend_tools=20, interval=12)
    assert note is not None and "budget of 30" in note and "up to 20 more" in note
    assert "`done` tool" in note

    # 刚调用过 goal：不提醒。
    records = [
        Record(1, None, 1, Input("task")),
        Record(2, 1, 1, call("g1", "goal")),
        Record(3, 2, 1, call("b1", "bash")),
    ]
    assert goal_reminder(records, budget_tools=30, extend_tools=20, interval=12) is None

    # 距上次 goal 超过 interval 个工具调用：再次提醒。
    many = [Record(1, None, 1, Input("task")), Record(2, 1, 1, call("g1", "goal"))]
    for i in range(12):
        many.append(Record(3 + i, 2 + i, 1, call(f"b{i}", "bash")))
    assert goal_reminder(many, budget_tools=30, extend_tools=20, interval=12) is not None

    # 有 active target（即使没有工具调用）：提醒。
    assert goal_reminder(
        [], budget_tools=30, extend_tools=20, interval=12, target_line="target: active, fix the router",
    ) is not None


def test_goal_reminder_lists_recent_focuses() -> None:
    """reminder 带最近 focus 行（id/状态/标题），供 switch/finish 选 id。"""
    from g0_core.harness_types.record import ToolCallPart
    from g0_core.harness_types.tool_contract import Call
    from g1_prompt import goal_reminder

    work = [Record(1, None, 1, Input("task")), Record(2, 1, 1, ToolCallPart(Call("b1", "bash", "{}")))]
    note = goal_reminder(
        work, budget_tools=30, extend_tools=20,
        recent_focuses=["focus 1: [done] old", "focus 2: [active] now"],
    )
    assert note is not None
    assert "Recent focuses" in note and "- focus 2: [active] now" in note and "- focus 1: [done] old" in note
    # 没有 recent_focuses：不带该块。
    plain = goal_reminder(work, budget_tools=30, extend_tools=20)
    assert plain is not None and "Recent focuses" not in plain
