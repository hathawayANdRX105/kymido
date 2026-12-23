"""g2_harness_runtime.completion：完成协议的纯规则（可见文本、complete_task 注入与参数）。"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import Call, Parameters, Risk
from g2_harness_runtime.completion import (
    COMPLETE_TASK_NAME,
    first_completion_call,
    has_visible_text,
    is_complete_arguments,
    prepare_tools,
)


def _complete(call_id: str = "complete", arguments: str = "{}") -> Call:
    return Call(call_id, COMPLETE_TASK_NAME, arguments)


def test_has_visible_text_requires_readable_characters() -> None:
    """只有标点或空白的报告不算有效内容。"""
    assert not has_visible_text("...")
    assert not has_visible_text(" \n\t")
    assert has_visible_text("ok")
    assert has_visible_text("报告")


def test_is_complete_arguments_accepts_empty_or_empty_object() -> None:
    """complete_task 参数：空、空对象合法；带字段或非法 JSON 不合法。"""
    assert is_complete_arguments("")
    assert is_complete_arguments("  ")
    assert is_complete_arguments("{}")
    assert not is_complete_arguments('{"report":"x"}')
    assert not is_complete_arguments("[1]")
    assert not is_complete_arguments("nope")
    assert not is_complete_arguments("null")


def test_prepare_tools_injects_single_complete_task() -> None:
    """应用工具保持原序；同名项被替换，complete_task 恰好出现一次。"""

    class Read:
        name = "read"
        description = ""
        risk = Risk.READ
        parameters = Parameters()

    class FakeComplete:
        name = COMPLETE_TASK_NAME
        description = "custom"
        risk = Risk.READ
        parameters = Parameters()

    tools = prepare_tools([Read(), FakeComplete()])
    assert [t.name for t in tools] == ["read", COMPLETE_TASK_NAME]
    assert tools[-1].description != "custom"


def test_first_completion_call_finds_index() -> None:
    """first_completion_call 返回第一个 complete_task 的下标，没有时返回 None。"""
    assert first_completion_call([Call("a", "read", "{}"), _complete("b")]) == 1
    assert first_completion_call([Call("a", "read", "{}")]) is None
