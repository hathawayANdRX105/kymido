"""`session_history` 工具：压缩后按 seq 查回历史的三级寻址查询。

三个 action（光标分页）：
- `overview`：最新检查点的结构化 section 摘要行（objective/requirements/...）；
- `entries(segment_id, cursor?)`：一个分段内的条目，一行式渲染；
- `entry(seq)`：单条历史原文（含摘要条目展开）。

渲染复用一行式格式 `[seq=N] tool read(path) ⇒ ok · 31 lines`，view 层可共用。
解锁：只在 `last_summary(history) is not None` 时由 ToolGate 放行——压缩发生
前活上下文即全量，无需工具。
"""

from __future__ import annotations

import json
from collections.abc import Callable

from g0_core.harness_types.record import (
    Assistant,
    Final,
    Input,
    Reasoning,
    Record,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, ToolError
from g1_harness_tools.common.args import ArgsError, arg_integer, arg_string, parse_args
from g1_harness_tools.common.results import make_result

SESSION_HISTORY_NAME = "session_history"

SESSION_HISTORY_DESCRIPTION = (
    "Look up compacted history. Three levels of addressing:\n"
    "- overview: the latest checkpoint's structured context (the Objective,\n"
    "  Requirements, ... sections that replaced the old history), paginated\n"
    "  when long;\n"
    "- entries(segment_id, cursor?): one-line entries of a declared goal/focus\n"
    "  segment, paginated (segment ids from the goal/focus declarations);\n"
    "- entry(seq): the full text of one history entry by its real seq.\n"
    "Only available after a compaction; use overview first, then narrow down."
)

PAGE_SIZE = 20
LINE_MAX_CHARS = 2000

OVERVIEW = "overview"
ENTRIES = "entries"
ENTRY = "entry"
_ACTIONS = (OVERVIEW, ENTRIES, ENTRY)


def entry_one_line(record: Record, kind_hint: str | None = None) -> str:
    """一条记录的一行式渲染：`[seq=N] tool read(path) ⇒ ok · 31 lines`。

    零模型格式：view 层与工具共用。tool_result 行带状态与行数；其余按 kind。
    """
    prefix = f"[seq={record.id}] "
    match record.part:
        case ToolCallPart(call):
            args = _compact(call.arguments)
            return f"{prefix}tool {call.name}({args})"
        case ToolResultPart(result):
            kind = kind_hint or "result"
            status = "error" if result.failed else "ok"
            lines = result.output.count("\n") + (1 if result.output and not result.output.endswith("\n") else 0)
            head = _compact(result.output.splitlines()[0] if result.output else "")
            return f"{prefix}{kind} ⇒ {status} · {lines} lines · {head}"
        case Input(text):
            return f"{prefix}user: {_compact(text)}"
        case Assistant(text) | Final(text):
            return f"{prefix}assistant: {_compact(text)}"
        case Reasoning(text):
            return f"{prefix}reasoning: {_compact(text)}"
        case Summary(text=text):
            return f"{prefix}summary: {_compact(text)}"
        case TurnEnd(stop):
            return f"{prefix}turn_end: {type(stop).__name__}"
    return f"{prefix}(unknown)"


def _compact(text: str, limit: int = LINE_MAX_CHARS) -> str:
    """单行化并截断。"""
    one_line = " ".join(text.split())
    if len(one_line) <= limit:
        return one_line
    return one_line[:limit] + " […truncated]"


class SessionHistoryTool:
    """按 seq 查回历史的只读查询工具（ToolGate 条件解锁）。"""

    name = SESSION_HISTORY_NAME
    description = SESSION_HISTORY_DESCRIPTION
    risk = Risk.READ
    parameters = Parameters(
        properties=(
            Property("action", Kind.STRING, "overview | entries | entry", enum_values=(OVERVIEW, ENTRIES, ENTRY)),
            Property("segment_id", Kind.INTEGER, "segment id from overview, for action=entries"),
            Property("cursor", Kind.INTEGER, "row offset for pagination (entries only)"),
            Property("seq", Kind.INTEGER, "the real seq of one history entry, for action=entry"),
        ),
        required=("action",),
    )

    def __init__(
        self,
        history: Callable[[], list[Record]],
        segments_loader: Callable[[], list[tuple[int, int, str, str]]],
        sections_loader: Callable[[], list[tuple[str, str]]] | None = None,
    ) -> None:
        """`history()` 返回当前活动路径记录；`segments_loader()` 返回
        (segment_id, ordinal, item_type, text) 元组序列（按序）；
        `sections_loader()` 返回最新检查点的 (section, text) 定稿（可缺省，
        缺省时 overview 退回旧的分段视图）。"""
        self._history = history
        self._segments = segments_loader
        self._sections = sections_loader

    # ---- action ----
    def _action_overview(self) -> str:
        """最新检查点的结构化 context：各 section 摘要行。"""
        if self._sections is not None:
            sections = self._sections()
            if sections:
                return self._overview_structured(sections)
        return self._overview_segments()

    def _overview_structured(self, sections: list[tuple[str, str]]) -> str:
        """结构化视图：每个 section 一行摘要（首行截断，带行数）。"""
        lines: list[str] = []
        for section, text in sections:
            head = text.splitlines()[0] if text else ""
            more = f" (+{len(text.splitlines()) - 1} lines)" if text.count("\n") else ""
            lines.append(f"{section}: {_compact(head, 160)}{more}")
        return "\n".join(lines) if lines else "no committed context sections"

    def _overview_segments(self) -> str:
        """声明分段视图（旧格式，sections 缺省时的兑底）。"""
        rows = self._segments()
        if not rows:
            return "no committed segments"
        segments: dict[int, list[tuple[int, str]]] = {}
        for _segment_id, ordinal, item_type, text in rows:
            segments.setdefault(_segment_id, []).append((ordinal, f"{item_type}: {text}"))
        lines = []
        for segment_id, items in sorted(segments.items()):
            seqs = [int(text.split("seq=")[1].split()[0]) for _ordinal, text in items if "seq=" in text]
            span = f"seq {min(seqs)}..{max(seqs)}" if seqs else "seq -"
            lines.append(f"segment {segment_id}: {len(items)} items · {span}")
            for _ordinal, text in items:
                lines.append(f"  - {_compact(text, 200)}")
        return "\n".join(lines)

    def _action_entries(self, args: dict[str, object]) -> str:
        """一个分段内的条目（光标分页）。"""
        segment_id = arg_integer(args, "segment_id")
        if segment_id is None:
            raise ToolError("entries requires segment_id (from overview)")
        cursor = arg_integer(args, "cursor") or 0
        rows = self._segments()
        seqs = [int(text.split("seq=")[1].split()[0]) for sid, _ordinal, _item_type, text in rows if sid == segment_id and "seq=" in text]
        if not seqs:
            raise ToolError(f"segment {segment_id} does not exist or has no anchored items")
        wanted = set(seqs)
        matching = [record for record in self._history() if record.id in wanted]
        window = matching[cursor:cursor + PAGE_SIZE]
        lines = [entry_one_line(record) for record in window]
        next_cursor = cursor + len(window)
        if next_cursor < len(matching):
            lines.append(f"(cursor={next_cursor}, {len(matching) - next_cursor} more)")
        return "\n".join(lines) if lines else "(no entries)"

    def _action_entry(self, args: dict[str, object]) -> str:
        """单条原文：seq 必须真实存在；假 seq 返回失败。"""
        seq = arg_integer(args, "seq")
        if seq is None:
            raise ToolError("entry requires integer seq")
        for record in self._history():
            if record.id == seq:
                return _full_text(record)
        raise ToolError(f"seq {seq} does not exist in history")

    # ---- Tool 契约 ----
    def invoke(self, call: Call, env: Env) -> Result:
        """按 action 分发；未知 action 与非法参数返回失败结果。"""
        try:
            args = parse_args(call)
            action = arg_string(args, "action")
            match action:
                case "overview":
                    return make_result(call, self._action_overview())
                case "entries":
                    return make_result(call, self._action_entries(args))
                case "entry":
                    return make_result(call, self._action_entry(args))
                case _:
                    raise ToolError("action must be overview | entries | entry")
        except (ToolError, ArgsError) as exc:
            return make_result(call, f"session_history failed: {exc}", failed=True)


def _full_text(record: Record) -> str:
    """单条记录的全文渲染（entry 动作）。"""
    match record.part:
        case ToolCallPart(call):
            return f"[seq={record.id}] tool {call.name}\narguments: {call.arguments}"
        case ToolResultPart(result):
            status = "error" if result.failed else "ok"
            return f"[seq={record.id}] tool result ⇒ {status}\n{result.output}"
        case Input(text):
            return f"[seq={record.id}] user\n{text}"
        case Assistant(text) | Final(text):
            return f"[seq={record.id}] assistant\n{text}"
        case Reasoning(text):
            return f"[seq={record.id}] reasoning\n{text}"
        case Summary(text=text):
            return f"[seq={record.id}] summary\n{text}"
        case TurnEnd(stop):
            return f"[seq={record.id}] turn end: {type(stop).__name__}"
    return f"[seq={record.id}] (unknown)"


def _dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
