"""g0_core.harness_types.state：只读记录投影、归并语义与 View。"""

from __future__ import annotations

from g0_core.harness_types.record import (
    Assistant,
    Final,
    Input,
    Record,
    Reasoning,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
    Completed,
)
from g0_core.harness_types.tool_contract import Call, Result
from g0_core.harness_types.state import Reducer, View, current_turn_start, last_summary, reducer_of, visible_start


def record(seq: int, part, parent: int | None = None, turn: int = 1) -> Record:
    """构造一条测试记录：默认父链连续。"""
    return Record(id=seq, parent_id=parent if parent is not None else (None if seq == 1 else seq - 1), turn_id=turn, part=part)


def test_last_summary_returns_last_checkpoint() -> None:
    """last_summary 返回最后一条 Summary，没有则 None。"""
    history = [
        record(1, Input("a")),
        record(2, Summary(1, "s1")),
        record(3, Input("b")),
        record(4, Summary(3, "s2")),
    ]
    summary = last_summary(history)
    assert summary is not None and summary.until == 3 and summary.text == "s2"
    assert last_summary([]) is None


def test_visible_start_filters_by_id_not_position() -> None:
    """visible_start 找第一条 id > until 的记录，而不是 summary 的位置。"""
    history = [
        record(1, Input("old")),
        record(2, Assistant("old reply")),
        record(3, Input("kept")),
        record(4, Assistant("kept reply")),
        record(5, Summary(2, "old summary")),
        record(6, Input("new")),
    ]
    assert visible_start(history) == 2
    assert visible_start([]) == 0


def test_current_turn_start_finds_last_input() -> None:
    """current_turn_start 是最后一条 Input 的下标；没有 input 时是 len。"""
    history = [record(1, Input("a")), record(2, Assistant("b")), record(3, Input("c")), record(4, Assistant("d"))]
    assert current_turn_start(history) == 2
    assert current_turn_start([record(1, Assistant("only"))]) == 1


def test_reducer_of_declares_each_part() -> None:
    """每种 Part 都有明确归并语义：普通记录 append、final exactly_one、summary 边界、turn_end last_value。"""
    assert reducer_of(Input("x")) is Reducer.APPEND
    assert reducer_of(Reasoning("x")) is Reducer.APPEND
    assert reducer_of(Assistant("x")) is Reducer.APPEND
    assert reducer_of(ToolCallPart(Call("c", "t", "{}"))) is Reducer.APPEND
    assert reducer_of(ToolResultPart(Result("c", "o", False))) is Reducer.APPEND
    assert reducer_of(Final("x")) is Reducer.EXACTLY_ONE
    assert reducer_of(Summary(1, "s")) is Reducer.BOUNDARY_LAST_VALUE
    assert reducer_of(TurnEnd(Completed())) is Reducer.LAST_VALUE


def test_view_projection_returns_latest_each_kind() -> None:
    """View 的投影方法与模块函数一致，last_final/last_tool_result/last_input 取最近一条。"""
    history = [
        record(1, Input("first")),
        record(2, ToolResultPart(Result("c1", "o1", False))),
        record(3, Final("f1")),
        record(4, Input("second")),
        record(5, ToolResultPart(Result("c2", "o2", True))),
        record(6, Final("f2")),
    ]
    view = View(session_id=7, turn_id=2, cwd="/tmp", records=history)
    assert view.visible_start() == visible_start(history)
    assert view.current_turn_start() == current_turn_start(history)
    assert view.last_final() == "f2"
    tool_result = view.last_tool_result()
    assert tool_result is not None and tool_result.output == "o2" and tool_result.failed
    assert view.last_input() == "second"
    assert view.last_summary() is None
