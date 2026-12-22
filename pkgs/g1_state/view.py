"""State 契约：记录序列的只读投影与归并语义。

kymido 的状态是 append-only 的 Record 列表，归并语义由 Part 的 tag 决定
（见 `reducer_of`）。本模块只读，不改写任何记录。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from g0_core.harness_types.record import (
    Assistant,
    Final,
    Input,
    Part,
    Reasoning,
    Record,
    SessionMeta,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Result


def last_summary(history: Sequence[Record]) -> Summary | None:
    """最后一条检查点（压缩摘要）；没有返回 None。"""
    for record in reversed(history):
        if isinstance(record.part, Summary):
            return record.part
    return None


def visible_start(history: Sequence[Record]) -> int:
    """可见记录的起始下标：第一条 `id > until` 的记录；没有检查点时是 0。

    可见记录不一定从最后一条 summary 之后开始——检查点写入前保留的最近 turn
    记录 id 也大于 until，必须按 id 过滤而不是按位置过滤。
    """
    last = last_summary(history)
    if last is None:
        return 0
    for index, record in enumerate(history):
        if record.id > last.until:
            return index
    return len(history)


def current_turn_start(history: Sequence[Record]) -> int:
    """当前 turn 的起点：最后一条 `Input` 记录的下标；没有 input 时是 len(history)。"""
    for index in range(len(history) - 1, -1, -1):
        if isinstance(history[index].part, Input):
            return index
    return len(history)


class Reducer(StrEnum):
    """与 LangGraph reducer 对应的归并语义声明。"""

    APPEND = "append"
    BOUNDARY_LAST_VALUE = "boundary_last_value"
    EXACTLY_ONE = "exactly_one"
    LAST_VALUE = "last_value"


def reducer_of(part: Part) -> Reducer:
    """Part 的归并语义声明。"""
    match part:
        case Input() | Reasoning() | Assistant() | ToolCallPart() | ToolResultPart():
            return Reducer.APPEND
        case Final():
            return Reducer.EXACTLY_ONE
        case Summary():
            return Reducer.BOUNDARY_LAST_VALUE
        case TurnEnd():
            return Reducer.LAST_VALUE


@dataclass(slots=True)
class View:
    """只读状态视图：prompt 渲染、模型请求与 checkpoint 快照共享同一投影。"""

    session_id: int
    turn_id: int
    cwd: str
    records: Sequence[Record]
    meta: SessionMeta = field(default_factory=SessionMeta)

    def last_summary(self) -> Summary | None:
        """最后一条检查点；没有返回 None。"""
        return last_summary(self.records)

    def visible_start(self) -> int:
        """可见记录的起始下标。"""
        return visible_start(self.records)

    def current_turn_start(self) -> int:
        """当前 turn 的起点。"""
        return current_turn_start(self.records)

    def last_final(self) -> str | None:
        """最近一条最终报告。"""
        for record in reversed(self.records):
            if isinstance(record.part, Final):
                return record.part.text
        return None

    def last_tool_result(self) -> Result | None:
        """最近一条工具结果。"""
        for record in reversed(self.records):
            if isinstance(record.part, ToolResultPart):
                return record.part.result
        return None

    def last_input(self) -> str | None:
        """最近一条用户输入。"""
        for record in reversed(self.records):
            if isinstance(record.part, Input):
                return record.part.text
        return None
