"""g2_harness_runtime.completion：完成协议纯规则（done 是唯一完成调用）。

done 是独立工具（无参数、常驻）；本文件只测 done 的识别与参数校验。
"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import Call, Parameters, Risk
from g2_harness_runtime.completion import (
    DONE_NAME,
    completion_arguments_ok,
    first_completion_call,
    has_visible_text,
    is_completion_call,
    prepare_tools,
)


def _done(call_id: str = "done", arguments: str = "{}") -> Call:
    """完成调用：done 工具（无参数）。"""
    return Call(call_id, DONE_NAME, arguments)


def test_has_visible_text_requires_readable_characters() -> None:
    """只有标点或空白的报告不算有效内容。"""
    assert not has_visible_text("...")
    assert not has_visible_text(" \n\t")
    assert has_visible_text("ok")
    assert has_visible_text("报告")


def test_is_completion_call_only_accepts_done() -> None:
    """完成调用识别：done 是，其他工具都不是（goal 不再是完成调用）。"""
    assert DONE_NAME == "done"
    assert is_completion_call(_done())
    assert is_completion_call(_done(arguments=""))
    assert not is_completion_call(Call("c", "goal", '{"action":"done"}'))
    assert not is_completion_call(Call("c", "read", "{}"))
    assert not is_completion_call(Call("c", "done_x", "{}"))


def test_completion_arguments_must_be_empty() -> None:
    """参数校验：done 无参数——空串、空对象合法；多字段或非对象拒绝。"""
    assert completion_arguments_ok(_done("c", ""))
    assert completion_arguments_ok(_done("c", "{}"))
    assert completion_arguments_ok(_done("c", "  "))
    assert not completion_arguments_ok(_done("c", '{"report":"x"}'))
    assert not completion_arguments_ok(_done("c", "not json"))
    assert not completion_arguments_ok(_done("c", "[1]"))


def test_first_completion_call_finds_index() -> None:
    """first_completion_call 返回第一个完成调用的下标，没有时返回 None。"""
    assert first_completion_call([Call("a", "read", "{}"), _done("b")]) == 1
    assert first_completion_call([Call("a", "read", "{}")]) is None


def test_prepare_tools_keeps_the_table_unchanged() -> None:
    """prepare_tools 原样返回（done 是常驻工具，已在工具表里，没有额外的控制工具要注入）。"""

    class Read:
        name = "read"
        description = ""
        risk = Risk.READ
        parameters = Parameters()

    tools = (Read(),)
    assert prepare_tools(tools) == tools
