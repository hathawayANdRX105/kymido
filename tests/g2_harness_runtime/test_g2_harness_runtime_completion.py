"""g2_harness_runtime.completion：完成协议纯规则（goal action=done 是唯一完成调用）。

complete_task 已并入 goal，不再是独立工具；本文件只测 goal done 的识别与参数校验。
"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import Call, Parameters, Risk
from g2_harness_runtime.completion import (
    GOAL_COMPLETE_ACTION,
    completion_arguments_ok,
    first_completion_call,
    has_visible_text,
    is_completion_call,
    prepare_tools,
)


def _done(call_id: str = "done", arguments: str = '{"action":"done"}') -> Call:
    """完成调用：goal action=done。"""
    return Call(call_id, "goal", arguments)


def test_has_visible_text_requires_readable_characters() -> None:
    """只有标点或空白的报告不算有效内容。"""
    assert not has_visible_text("...")
    assert not has_visible_text(" \n\t")
    assert has_visible_text("ok")
    assert has_visible_text("报告")


def test_is_completion_call_only_accepts_goal_done() -> None:
    """完成调用识别：goal action=done 是，其他 goal 动作与其他工具都不是。"""
    assert GOAL_COMPLETE_ACTION == "done"
    assert is_completion_call(_done())
    assert not is_completion_call(Call("c", "goal", '{"action":"show"}'))
    assert not is_completion_call(Call("c", "goal", "{}"))
    assert not is_completion_call(Call("c", "read", '{"action":"done"}'))
    assert not is_completion_call(Call("c", "goal", "not json"))


def test_completion_arguments_must_be_exactly_done() -> None:
    """参数校验：必须且只能是 {"action":"done"}；多字段或别的动作都不合法。"""
    assert completion_arguments_ok(_done())
    assert not completion_arguments_ok(Call("c", "goal", '{"action":"done","brief":"x"}'))
    assert not completion_arguments_ok(Call("c", "goal", '{"action":"focus_next"}'))
    assert not completion_arguments_ok(Call("c", "goal", "{}"))
    assert not completion_arguments_ok(Call("c", "goal", "nope"))


def test_first_completion_call_finds_index() -> None:
    """first_completion_call 返回第一个完成调用的下标，没有时返回 None。"""
    assert first_completion_call([Call("a", "read", "{}"), _done("b")]) == 1
    assert first_completion_call([Call("a", "read", "{}")]) is None


def test_prepare_tools_keeps_the_table_unchanged() -> None:
    """prepare_tools 原样返回（没有控制工具要注入；goal 已在工具表里）。"""

    class Read:
        name = "read"
        description = ""
        risk = Risk.READ
        parameters = Parameters()

    tools = (Read(),)
    assert prepare_tools(tools) == tools
