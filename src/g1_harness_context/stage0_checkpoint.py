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
from g0_core.harness_types.context_options import CHARS_PER_TOKEN
from g0_core.harness_types.state import current_turn_start as _state_current_turn_start
from g0_core.harness_types.state import last_summary as _state_last_summary
from g0_core.harness_types.state import visible_start as _state_visible_start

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
    """向渲染结果追加「前缀 + 截断文本 + 空行」三行（S4 折叠复用）。"""
    out.append(prefix)
    out.append(_truncate_utf8(text, cap))
    out.append("\n")


def last_summary(history: Sequence[Record]) -> Summary | None:
    """最后一条检查点；没有返回 None。"""
    return _state_last_summary(history)


def visible_start(history: Sequence[Record]) -> int:
    """可见记录的起始下标：第一条 `id > until` 的记录；没有检查点时是 0。

    注意可见记录不一定从最后一条 summary 之后开始——检查点写入前保留的最近
    turn 记录 id 也大于 until，必须按 id 过滤而不是按位置过滤。
    """
    return _state_visible_start(history)


def current_turn_start(history: Sequence[Record]) -> int:
    """当前 turn 的起点：最后一条 `Input` 记录的下标；没有 input 时是 len。"""
    return _state_current_turn_start(history)


def _record_tokens(record: Record) -> int:
    """单条记录的大致 token 数（口径与 stage0_budget.estimate_visible_tokens 一致）。"""
    part = record.part
    match part:
        case Input(text) | Assistant(text) | Final(text):
            return len(text.encode("utf-8")) // CHARS_PER_TOKEN
        case ToolCallPart(call):
            return (len(call.name.encode("utf-8")) + len(call.arguments.encode("utf-8"))) // CHARS_PER_TOKEN
        case ToolResultPart(result):
            return len(result.output.encode("utf-8")) // CHARS_PER_TOKEN
        case _:
            return 0


def cut_for_tokens(history: Sequence[Record], keep_tokens: int) -> int | None:
    """turn 内压缩的切点：保留尾部约 keep_tokens 的可见记录，返回切点下标。

    从可见末尾往回累加，直到再多一条就超过 keep_tokens；切点必须 > visible_start，
    否则返回 None（没有可压缩的内容）。这个切点落在当前 turn 内部（不要求是 Input
    边界），给单 turn 长循环（如终端任务）在中途留一个检查点。
    """
    if keep_tokens <= 0:
        return None
    from_index = visible_start(history)
    total = len(history)
    acc = 0
    cut = total
    while cut > from_index:
        tokens = _record_tokens(history[cut - 1])
        if acc + tokens > keep_tokens and cut < total:
            break
        acc += tokens
        cut -= 1
    if cut <= from_index or cut >= total:
        return None
    return cut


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
        if isinstance(history[i].part, Input):
            seen += 1
            if seen == keep_turns:
                return None if i == from_index else i
    return None


def _summary_line(part: object, seq: int | None = None) -> str | None:
    """把一条可见记录渲染成摘要提示词的一行；不参与摘要的记录返回 None。

    `seq` 非空时每行加 `[seq=N]` 前缀（压缩会话协议：LLM 只能引用真实存在的锚点，
    配合工具层校验闭环）；None 表示旧格式，无前缀。
    """
    prefix = "" if seq is None else f"[seq={seq}] "
    match part:
        case Input(text):
            return f"{prefix}user: {_truncate_utf8(text, TEXT_MAX_CHARS)}\n"
        case Assistant(text) | Final(text):
            return f"{prefix}assistant: {_truncate_utf8(text, TEXT_MAX_CHARS)}\n"
        case ToolCallPart(call):
            return f"{prefix}tool_call {call.name}: {_truncate_utf8(call.arguments, ENTRY_MAX_CHARS)}\n"
        case ToolResultPart(result):
            return f"{prefix}tool_result: {_truncate_utf8(result.output, ENTRY_MAX_CHARS)}\n"
        case Summary(text=text):
            return f"{prefix}summary: {_truncate_utf8(text, ENTRY_MAX_CHARS)}\n"
        case Reasoning() | TurnEnd():
            return None
    return None


def render_for_summary(history: Sequence[Record], from_index: int, to_index: int) -> str:
    """把 [from, to) 的记录渲染成摘要提示词用的纯文本（无 seq 前缀，旧格式）。"""
    lines = (_summary_line(history[i].part) for i in range(from_index, min(to_index, len(history))))
    return "".join(line for line in lines if line is not None)


def render_for_summary_anchored(history: Sequence[Record], from_index: int, to_index: int) -> str:
    """同 render_for_summary，但每行带 `[seq=N]` 前缀（压缩会话用）。

    `N` 是记录的真实 seq（history 里的 id），也是工具校验的唯一锚点。
    """
    out: list[str] = []
    for index in range(from_index, min(to_index, len(history))):
        record = history[index]
        line = _summary_line(record.part, seq=record.id)
        if line is not None:
            out.append(line)
    return "".join(out)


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
    if isinstance(args, dict) and isinstance(args.get("path"), str):
        return args["path"]
    return None
