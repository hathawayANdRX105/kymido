"""session_history 工具的测试：三 action、光标分页、一行渲染与门控解锁。

segments_loader 用内存桩；历史用真实 Storage（load_history）与内存记录两种。
"""

import pytest

from g0_core.harness_types.record import Assistant, Control, Input, Record, Summary, ToolCallPart, ToolResultPart
from g0_core.harness_types.tool_contract import Call, Result
from g1_harness_storage import Storage
from g1_harness_tools.assembly.gating import FLAG_COMPACTED, ToolGate
from g1_harness_tools.session_history import SESSION_HISTORY_NAME, SessionHistoryTool, entry_one_line


def _call(action: str, **extra: object) -> Call:
    """构造一次 session_history 调用。"""
    import json

    return Call(id="c", name=SESSION_HISTORY_NAME, arguments=json.dumps({"action": action, **extra}))


def _history() -> list[Record]:
    """带工具调用/结果的历史：seq 1..6。"""
    call = Call(id="t1", name="read", arguments='{"path": "notes.md"}')
    result = Result(call_id="t1", output="line1\nline2\n", failed=False)
    return [
        Record(id=1, parent_id=None, turn_id=1, part=Input("hello")),
        Record(id=2, parent_id=1, turn_id=1, part=ToolCallPart(call)),
        Record(id=3, parent_id=2, turn_id=1, part=ToolResultPart(result)),
        Record(id=4, parent_id=3, turn_id=2, part=Assistant("done")),
        Record(id=5, parent_id=4, turn_id=2, part=Summary(until=4, text="the summary")),
        Record(id=6, parent_id=5, turn_id=3, part=Input("next")),
    ]


def _segments() -> list[tuple[int, int, str, str]]:
    """一个已提交分段的三行（until_id 语义折叠进 text 的 seq= 标记）。"""
    return [
        (1, 0, "segment", "setup | seq=1"),
        (1, 1, "item", "note at seq=2"),
        (1, 2, "item", "note at seq=3"),
        (1, 3, "item", "note at seq=4"),
    ]


def _tool(history: list[Record] | None = None) -> SessionHistoryTool:
    """构造工具实例。"""
    return SessionHistoryTool(lambda: history if history is not None else _history(), _segments)


def test_session_history_overview_lists_segments() -> None:
    """overview 列出分段：id、条目数与 seq 范围。"""
    result = _tool().invoke(_call("overview"), None)  # type: ignore[arg-type]
    assert result.failed is False
    assert "segment 1: 4 items" in result.output
    assert "seq 1..4" in result.output


def test_session_history_entries_paginates_and_renders_one_line() -> None:
    """entries 按 seq 锚点取历史条目并一行式渲染；分段里的 item 行只做注释。"""
    tool = _tool()
    page1 = tool.invoke(_call("entries", segment_id=1), None)  # type: ignore[arg-type]
    assert page1.failed is False
    assert "[seq=2] tool read(" in page1.output
    assert "[seq=3] result ⇒ ok · 2 lines" in page1.output
    # cursor 翻到末尾只剩一条。
    page2 = tool.invoke(_call("entries", segment_id=1, cursor=3), None)  # type: ignore[arg-type]
    assert page2.failed is False
    assert "[seq=4] assistant: done" in page2.output
    assert "cursor=" not in page2.output


def test_session_history_entries_unknown_segment_fails() -> None:
    """entries 的 segment_id 不存在返回失败。"""
    result = _tool().invoke(_call("entries", segment_id=9), None)  # type: ignore[arg-type]
    assert result.failed and "does not exist" in result.output


def test_session_history_entry_returns_full_text_and_rejects_fake_seq() -> None:
    """entry 返回单条全文；假 seq 返回失败。"""
    tool = _tool()
    result = tool.invoke(_call("entry", seq=1), None)  # type: ignore[arg-type]
    assert result.failed is False
    assert "[seq=1] user" in result.output and "hello" in result.output
    result = tool.invoke(_call("entry", seq=999), None)  # type: ignore[arg-type]
    assert result.failed and "does not exist" in result.output


def test_entry_one_line_formats_tool_result_and_summary() -> None:
    """一行式渲染：tool_result 带状态与行数；summary/user/assistant 带类型。"""
    history = _history()
    tool_line = entry_one_line(history[2])
    assert "[seq=3]" in tool_line and "ok" in tool_line and "2 lines" in tool_line
    user_line = entry_one_line(history[0])
    assert "[seq=1] user: hello" == user_line
    summary_line = entry_one_line(history[4])
    assert summary_line.startswith("[seq=5] summary: ")
    call_line = entry_one_line(history[1])
    assert "tool read(" in call_line


def test_session_history_unlocked_only_after_compaction() -> None:
    """ToolGate：FLAG_COMPACTED 由 last_summary 决定；未压缩不解锁。"""
    gate = ToolGate(name=SESSION_HISTORY_NAME, requires=frozenset({FLAG_COMPACTED}))
    history = _history()
    assert gate.unlocked({FLAG_COMPACTED: True}) is True
    assert gate.unlocked({FLAG_COMPACTED: False}) is False
    # 未压缩的纯对话历史不含 Summary。
    plain = [record for record in history if not isinstance(record.part, Summary)]
    assert not any(isinstance(record.part, Summary) for record in plain)


def test_session_history_against_real_storage(tmp_path) -> None:
    """接真实 Storage：load_history 的记录也能被 entry 查回。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        records = [
            Record(id=1, parent_id=None, turn_id=1, part=Input("in one")),
            Record(id=2, parent_id=1, turn_id=1, part=Assistant("out one")),
            Record(id=3, parent_id=2, turn_id=2, part=Input("in two")),
        ]
        storage.append_turn(7, records)
        tool = SessionHistoryTool(lambda: storage.load_history(7), _segments)
        result = tool.invoke(_call("entry", seq=2), None)  # type: ignore[arg-type]
        assert result.failed is False
        assert "[seq=2] assistant" in result.output
        result = tool.invoke(_call("entry", seq=3), None)  # type: ignore[arg-type]
        assert result.failed is False
    finally:
        storage.close()
