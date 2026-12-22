"""Stage 0 数据层：检查点契约与历史读取规则（S1~S5 共享）。

检查点是一条 `Summary{until, text}` 记录：`id <= until` 的记录已由摘要取代，
发给模型时跳过；records 本身永远保留（回放/审计用）。
"""

from __future__ import annotations

import json
from collections.abc import Sequence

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
)

# 单条记录在摘要提示词里的最大字符数：工具输出最容易撑爆摘要请求。
ENTRY_MAX_CHARS = 4_000
# 文本类（input/assistant）条目的上限。
TEXT_MAX_CHARS = 2_000


def _truncate_utf8(text: str, cap: int) -> str:
    """按 UTF-8 字节数截断；不切断码点，超长时追加标记。"""
    raw = text.encode("utf-8")
    if len(raw) <= cap:
        return text
    end = cap
    while end < len(raw) and (raw[end] & 0xC0) == 0x80:
        end += 1
    return raw[:end].decode("utf-8", errors="strict") + " [...truncated]"


def _append_entry(out: list[str], prefix: str, text: str, cap: int) -> None:
    out.append(prefix)
    out.append(_truncate_utf8(text, cap))
    out.append("\n")


def last_summary(history: Sequence[Record]) -> Summary | None:
    """最后一条检查点；没有返回 None。"""
    for record in reversed(history):
        match record.part:
            case Summary() as summary:
                return summary
            case _:
                continue
    return None


def visible_start(history: Sequence[Record]) -> int:
    """可见记录的起始下标：第一条 `id > until` 的记录；没有检查点时是 0。

    注意可见记录不一定从最后一条 summary 之后开始——检查点写入前保留的最近
    turn 记录 id 也大于 until，必须按 id 过滤而不是按位置过滤。
    """
    last = last_summary(history)
    if last is None:
        return 0
    for index, record in enumerate(history):
        if record.id > last.until:
            return index
    return len(history)


def current_turn_start(history: Sequence[Record]) -> int:
    """当前 turn 的起点：最后一条 `Input` 记录的下标；没有 input 时是 len。"""
    for index in range(len(history) - 1, -1, -1):
        match history[index].part:
            case Input():
                return index
            case _:
                continue
    return len(history)


def cut_for_turns(history: Sequence[Record], keep_turns: int) -> int | None:
    """保留最近 `keep_turns` 个 turn，返回这些 turn 的第一条 `Input` 下标。

    切点之前的可见记录都进摘要。返回值一定 > visible_start，否则返回 None。
    """
    if keep_turns == 0:
        return None
    from_index = visible_start(history)
    turn_start = current_turn_start(history)
    seen = 0
    i = min(turn_start + 1, len(history))
    while i > from_index:
        i -= 1
        match history[i].part:
            case Input():
                seen += 1
                if seen == keep_turns:
                    return None if i == from_index else i
            case _:
                continue
    return None


def _summary_line(part: object) -> str | None:
    """把一条可见记录渲染成摘要提示词的一行；不参与摘要的记录返回 None。"""
    match part:
        case Input(text):
            return f"user: {_truncate_utf8(text, TEXT_MAX_CHARS)}\n"
        case Assistant(text) | Final(text):
            return f"assistant: {_truncate_utf8(text, TEXT_MAX_CHARS)}\n"
        case ToolCallPart(call):
            return f"tool_call {call.name}: {_truncate_utf8(call.arguments, ENTRY_MAX_CHARS)}\n"
        case ToolResultPart(result):
            return f"tool_result: {_truncate_utf8(result.output, ENTRY_MAX_CHARS)}\n"
        case Summary(text=text):
            return f"summary: {_truncate_utf8(text, ENTRY_MAX_CHARS)}\n"
        case Reasoning() | TurnEnd():
            return None
    return None


def render_for_summary(history: Sequence[Record], from_index: int, to_index: int) -> str:
    """把 [from, to) 的记录渲染成摘要提示词用的纯文本。"""
    lines = (_summary_line(history[i].part) for i in range(from_index, min(to_index, len(history))))
    return "".join(line for line in lines if line is not None)


def render_dialogue(history: Sequence[Record], from_index: int, to_index: int) -> str:
    """只渲染对话文本（input/assistant）：S4 折叠时保留用户指令与结论。"""
    out: list[str] = []
    for index in range(from_index, min(to_index, len(history))):
        match history[index].part:
            case Input(text):
                _append_entry(out, "user: ", text, TEXT_MAX_CHARS)
            case Assistant(text) | Final(text):
                _append_entry(out, "assistant: ", text, TEXT_MAX_CHARS)
            case _:
                continue
    return "".join(out)


def read_path(arguments: str) -> str | None:
    """解析 read 工具参数里的 path；参数非法返回 None。"""
    try:
        args = json.loads(arguments)
    except (ValueError, TypeError):
        return None
    match args:
        case {"path": str() as path}:
            return path
        case _:
            return None
