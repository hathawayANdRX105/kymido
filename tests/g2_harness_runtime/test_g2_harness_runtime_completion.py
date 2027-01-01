"""g2_harness_runtime.completion：回复完成协议的纯规则。

判定依据是协议事实（finish_reason + 可见正文 + 目标是否打开），不再靠独立 done 工具。
"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import Call, Parameters, Risk
from g2_harness_runtime.completion import (
    ReplyVerdict,
    classify_reply,
    has_visible_text,
    is_goal_close,
    prepare_tools,
)
from g1_harness_tools.assembly.builder import build as build_toolset
from g1_harness_tools.assembly.platform_profile import PlatformProfile
from g1_harness_tools.assembly.preset import UsagePreset
from g1_prompt import registry as prompt_registry


def test_has_visible_text_requires_readable_characters() -> None:
    """只有标点或空白的正文不算有效回复。"""
    assert not has_visible_text("...")
    assert not has_visible_text(" \n\t")
    assert has_visible_text("ok")
    assert has_visible_text("报告")


def test_classify_reply_tool_calls_never_finishes() -> None:
    """有工具调用时回复未结束，不管 finish_reason 与目标状态。"""
    assert classify_reply(True, "tool_calls", "", False) is ReplyVerdict.TOOL_CALLS
    assert classify_reply(True, "tool_calls", "正在查", True) is ReplyVerdict.TOOL_CALLS


def test_classify_reply_stop_without_goal_finalizes() -> None:
    """无目标时 stop + 可见正文就是最终回复（简单对话一次到位）。"""
    assert classify_reply(False, "stop", "结论", False) is ReplyVerdict.FINAL
    assert classify_reply(False, None, "结论", False) is ReplyVerdict.FINAL  # 上游没给终态按 stop


def test_classify_reply_goal_open_holds_reply() -> None:
    """目标开着时 stop + 正文不算完成，扣住继续请求。"""
    assert classify_reply(False, "stop", "我先停一下", True) is ReplyVerdict.GOAL_OPEN


def test_classify_reply_empty_stop_is_not_a_reply() -> None:
    """stop + 不可见正文不是回复。"""
    assert classify_reply(False, "stop", "\n\n", False) is ReplyVerdict.EMPTY
    assert classify_reply(False, "stop", "", True) is ReplyVerdict.EMPTY


def test_is_goal_close_only_accepts_goal_done() -> None:
    """只有 goal(action="done") 是目标收尾。"""
    assert is_goal_close(Call("c", "goal", '{"action":"done"}'))
    assert not is_goal_close(Call("c", "goal", '{"action":"set","title":"x"}'))
    assert not is_goal_close(Call("c", "goal", "not json"))
    assert not is_goal_close(Call("c", "done", "{}"))
    assert not is_goal_close(Call("c", "read", "{}"))


def test_prepare_tools_keeps_the_table_unchanged() -> None:
    """prepare_tools 原样返回，不注入额外工具。"""
    profile = PlatformProfile.detect()
    preset = UsagePreset.initial(profile.os, profile.pwsh is not None)
    tools = build_toolset(profile, preset, prompts=prompt_registry).tools
    assert prepare_tools(tools) == tools
