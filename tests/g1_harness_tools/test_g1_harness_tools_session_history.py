"""session_history 工具的测试：overview/list/query/entry、分页与总数、一行渲染与门控解锁。"""

from __future__ import annotations

import pytest

from g0_core.harness_types.record import Assistant, Input, Record, Summary, ToolCallPart, ToolResultPart
from g0_core.harness_types.tool_contract import Call, Result
from g1_harness_storage import Storage
from g1_harness_tools.assembly.gating import FLAG_COMPACTED, ToolGate
from g1_harness_tools.session_history import SESSION_HISTORY_NAME, SessionHistoryTool, entry_one_line
from g1_prompt import registry as prompt_registry

SUMMARY_TEXT = "Objective\nfix the login bug\n\nCompleted\n- read notes.md\n- ran the test\n\nNext Move\n1. patch it"


def _call(action: str, **extra: object) -> Call:
    """构造一次 session_history 调用。"""
    import json

    return Call(id="c", name=SESSION_HISTORY_NAME, arguments=json.dumps({"action": action, **extra}))


def _history() -> list[Record]:
    """带工具调用/结果与 Summary 检查点的历史：seq 1..6。"""
    call = Call(id="t1", name="read", arguments='{"path": "notes.md"}')
    result = Result(call_id="t1", output="line1\nline2\n", failed=False)
    return [
        Record(id=1, parent_id=None, turn_id=1, part=Input("hello")),
        Record(id=2, parent_id=1, turn_id=1, part=ToolCallPart(call)),
        Record(id=3, parent_id=2, turn_id=1, part=ToolResultPart(result)),
        Record(id=4, parent_id=3, turn_id=2, part=Assistant("done")),
        Record(id=5, parent_id=4, turn_id=2, part=Summary(until=4, text=SUMMARY_TEXT)),
        Record(id=6, parent_id=5, turn_id=3, part=Input("next")),
    ]


def _tool(history: list[Record] | None = None) -> SessionHistoryTool:
    """构造工具实例（历史来自内存记录）。"""
    return SessionHistoryTool(lambda: history if history is not None else _history(), prompts=prompt_registry)


def test_overview_outlines_the_latest_summary_text() -> None:
    """overview 来自最新 Summary 记录的原文（与模型看到的摘要同源）：段名 + 首行 + 行数。"""
    result = _tool().invoke(_call("summary"), None)  # type: ignore[arg-type]
    assert result.failed is False
    assert "[seq=5] summary until=4" in result.output
    assert "Objective: fix the login bug" in result.output
    assert "Completed: - read notes.md (+1 lines)" in result.output
    assert "Next Move: 1. patch it" in result.output
    assert "Requirements" not in result.output


def test_overview_without_summary_says_so() -> None:
    """没有 Summary 记录：overview 说没有压缩摘要（不编造）。"""
    plain = [record for record in _history() if not isinstance(record.part, Summary)]
    result = _tool(plain).invoke(_call("summary"), None)  # type: ignore[arg-type]
    assert result.failed is False and "no compacted summary" in result.output


def test_summary_section_returns_that_sections_full_body() -> None:
    """summary(section=...)：返回该段全文（大小写不敏感）；没有该段报错。"""
    tool = _tool()
    got = tool.invoke(_call("summary", section="completed"), None)  # type: ignore[arg-type]
    assert got.failed is False
    assert "Completed" in got.output and "- read notes.md" in got.output and "- ran the test" in got.output
    assert "Objective" not in got.output
    missing = tool.invoke(_call("summary", section="decisions"), None)  # type: ignore[arg-type]
    assert missing.failed and "no section" in missing.output


def test_list_paginates_with_total_count() -> None:
    """list(limit, offset)：一行式索引按 seq 升序分页，表头带总数；越界空页；负数拒绝。"""
    tool = _tool()
    page = tool.invoke(_call("list", limit=2, offset=1), None)  # type: ignore[arg-type]
    assert page.failed is False
    assert "history: 6 total, showing 2-3, offset 1, limit 2" in page.output
    assert "[seq=2] tool read(" in page.output
    assert "[seq=3] result ⇒ ok · 2 lines" in page.output
    assert "[seq=1]" not in page.output and "[seq=4]" not in page.output
    beyond = tool.invoke(_call("list", limit=5, offset=50), None)  # type: ignore[arg-type]
    assert "history: 6 total" in beyond.output and "empty page" in beyond.output
    assert tool.invoke(_call("list", limit=-1), None).failed  # type: ignore[arg-type]
    assert tool.invoke(_call("list", offset=-1), None).failed  # type: ignore[arg-type]


def test_query_matches_content_case_insensitive_with_snippet() -> None:
    """query(pattern)：不区分大小写子串匹配（用户/助手/工具调用/结果/摘要），带片段与总数。"""
    tool = _tool()
    hit = tool.invoke(_call("query", pattern="line1"), None)  # type: ignore[arg-type]
    assert hit.failed is False
    assert "query 'line1': 1 total" in hit.output
    assert "[seq=3] result:" in hit.output and "line1" in hit.output
    # 大小写不敏感；命中摘要文本。
    summary_hit = tool.invoke(_call("query", pattern="LOGIN BUG"), None)  # type: ignore[arg-type]
    assert "1 total" in summary_hit.output and "[seq=5] summary:" in summary_hit.output
    # 命中工具调用参数。
    call_hit = tool.invoke(_call("query", pattern="notes.md"), None)  # type: ignore[arg-type]
    assert "[seq=2] tool read:" in call_hit.output
    # 没有命中：0 total。
    none = tool.invoke(_call("query", pattern="zzz-not-there"), None)  # type: ignore[arg-type]
    assert "0 total" in none.output
    # 缺 pattern：失败。
    assert tool.invoke(_call("query"), None).failed  # type: ignore[arg-type]


def test_query_paginates_with_total() -> None:
    """query 也分页：limit/offset 与总数表头。"""
    tool = _tool()
    page = tool.invoke(_call("query", pattern="e", limit=1, offset=1), None)  # type: ignore[arg-type]
    assert page.failed is False
    header = page.output.splitlines()[0]
    assert "total" in header and "showing 2-2, offset 1, limit 1" in header
    assert len(page.output.splitlines()) == 2


def test_session_history_entry_returns_full_text_and_rejects_fake_seq() -> None:
    """entry 返回单条全文；假 seq 返回失败。"""
    tool = _tool()
    result = tool.invoke(_call("read", seq=1), None)  # type: ignore[arg-type]
    assert result.failed is False
    assert "[seq=1] user" in result.output and "hello" in result.output
    result = tool.invoke(_call("read", seq=999), None)  # type: ignore[arg-type]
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
    """接真实 Storage：load_history 的记录也能被 entry / list / query 查回。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        records = [
            Record(id=1, parent_id=None, turn_id=1, part=Input("in one")),
            Record(id=2, parent_id=1, turn_id=1, part=Assistant("out one")),
            Record(id=3, parent_id=2, turn_id=2, part=Input("in two")),
        ]
        storage.append_turn(7, records)
        tool = SessionHistoryTool(lambda: storage.load_history(7), prompts=prompt_registry)
        result = tool.invoke(_call("read", seq=2), None)  # type: ignore[arg-type]
        assert result.failed is False
        assert "[seq=2] assistant" in result.output
        result = tool.invoke(_call("read", seq=3), None)  # type: ignore[arg-type]
        assert result.failed is False
        listed = tool.invoke(_call("list"), None)  # type: ignore[arg-type]
        assert "history: 3 total" in listed.output
        queried = tool.invoke(_call("query", pattern="two"), None)  # type: ignore[arg-type]
        assert "[seq=3] user:" in queried.output
    finally:
        storage.close()
