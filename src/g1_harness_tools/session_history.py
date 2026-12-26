"""`session_history` 工具：压缩后按 seq 查回历史的只读查询。

四个 action（都基于当前活动路径的记录）：
- `summary(section?)`：最新检查点（Summary 记录）的**原文**大纲——与模型看到的
  `[context summary]` 完全同源：每条 section 一行（名字 + 首行 + 行数）；
  给 section 返回该段全文（大小写不敏感）；
- `list(limit?, offset?)`：全部记录的一行式索引（按 seq 升序），分页，带总数；
- `query(pattern, limit?, offset?)`：内容模糊匹配（不区分大小写子串，类 grep），
  在输入/助手/思考/工具调用/工具结果/摘要的文本里找，返回命中 seq + 片段 + 总数；
- `read(seq)`：单条历史原文（含摘要条目展开）。

为什么 summary 读 Summary 原文而不是 context_sections 表：后者存的是原始 section
行（带 [seq=N] 引用、与定稿对不上），读原文才和模型看到的摘要一致。

渲染复用一行式格式 `[seq=N] tool read(path) ⇒ ok · 31 lines`，view 层可共用。
解锁：只在 `last_summary(history) is not None` 时由 ToolGate 放行——压缩发生
前活上下文即全量，无需工具。读面（本工具）与写面（context）分属两个权限面，
不合并：写只在压缩会话出现、读只在压缩后出现，生命周期不同。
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
    "Look up the session history that compaction has replaced. Available only after a compaction: the live context "
    "then keeps only the summary and recent turns. "
    "action=summary returns the latest compaction summary (the same text shown as [context summary]) as an outline, "
    "one line per section with its first line and line count; pass section to read that section's full body. "
    "action=list returns a one-line index of every record by seq, oldest first, paginated with limit (default 20) and "
    "offset; the header states the total count. "
    "action=query searches record contents (user, assistant and reasoning text, tool calls, tool results, summary) for "
    "a case-insensitive substring pattern, like grep; pass pattern and optional limit/offset; each match shows its seq "
    "and a snippet. "
    "action=read returns the full text of one record by its real seq. "
    "Example: {\"action\":\"summary\"}, {\"action\":\"query\",\"pattern\":\"timeout\"}, then "
    "{\"action\":\"read\",\"seq\":42}. "
    "seq is the record id shown as [seq=N] in the compacted history; a seq that does not exist fails."
)

PAGE_SIZE = 20
LINE_MAX_CHARS = 2000

SUMMARY = "summary"
LIST = "list"
QUERY = "query"
READ = "read"
_ACTIONS = (SUMMARY, LIST, QUERY, READ)

# 压缩定稿（Summary 记录原文）里的段名：整行等于其中之一即新段开头。
SUMMARY_LABELS = (
    "Objective",
    "Requirements",
    "Decisions",
    "Completed",
    "Active",
    "Blocked",
    "Next Move",
    "Relevant Files",
    "Important Context",
)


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


def _record_text(record: Record) -> str:
    """一条记录可被 query 搜索的文本（空串表示不参与搜索）。"""
    match record.part:
        case Input(text) | Assistant(text) | Final(text) | Reasoning(text) | Summary(text=text):
            return text
        case ToolCallPart(call):
            return f"{call.name} {call.arguments}"
        case ToolResultPart(result):
            return result.output
        case TurnEnd():
            return ""
    return ""


def _match_snippet(text: str, needle: str, width: int = 160) -> str:
    """命中片段：包含 needle 的窗口，单行化并加省略号。"""
    lowered = text.lower()
    pos = lowered.find(needle.lower())
    if pos < 0:
        return ""
    half = max(0, width // 2)
    start = max(0, pos - half)
    end = min(len(text), pos + len(needle) + half)
    piece = " ".join(text[start:end].split())
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{piece}{suffix}"


def _match_line(record: Record, snippet: str) -> str:
    """query 命中行：`[seq=N] <类型>: <片段>`。"""
    part = record.part
    if isinstance(part, Input):
        kind = "user"
    elif isinstance(part, (Assistant, Final)):
        kind = "assistant"
    elif isinstance(part, Reasoning):
        kind = "reasoning"
    elif isinstance(part, ToolCallPart):
        kind = f"tool {part.call.name}"
    elif isinstance(part, ToolResultPart):
        kind = "result"
    elif isinstance(part, Summary):
        kind = "summary"
    else:
        kind = "record"
    return f"[seq={record.id}] {kind}: {snippet}"


def _split_summary(text: str) -> list[tuple[str, list[str]]]:
    """把定稿纯文本拆成 [(段名, 行列表)]：整行等于 9 段名之一（或 `## ` 前缀）开新段。"""
    blocks: list[tuple[str, list[str]]] = []
    name = "(intro)"
    body: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        label = line[3:].strip() if line.startswith("## ") else line
        if label in SUMMARY_LABELS:
            if body or blocks:
                blocks.append((name, body))
            name, body = label, []
            continue
        body.append(raw)
    if body or not blocks:
        blocks.append((name, body))
    return blocks


def _page_window(total: int, offset: int, limit: int | None, label: str, page_size: int = PAGE_SIZE) -> tuple[int, int, str]:
    """分页窗口与表头：返回 (start, size, header)。limit=None 用默认页大小。"""
    size = page_size if limit is None else limit
    if size < 0:
        raise ToolError(f"{label} limit must be >= 0")
    if offset < 0:
        raise ToolError(f"{label} offset must be >= 0")
    end = offset + size
    if total == 0:
        header = f"{label}: 0 total"
    elif offset >= total:
        header = f"{label}: {total} total (offset {offset}, limit {size}; empty page)"
    else:
        header = f"{label}: {total} total (offset {offset}, limit {size}; showing {offset + 1}-{min(end, total)})"
    return offset, size, header


class SessionHistoryTool:
    """按 seq 查回历史的只读查询工具（ToolGate 条件解锁）。"""

    name = SESSION_HISTORY_NAME
    description = SESSION_HISTORY_DESCRIPTION
    risk = Risk.READ
    parameters = Parameters(
        properties=(
            Property("action", Kind.STRING, "summary | list | query | read", enum_values=_ACTIONS),
            Property("section", Kind.STRING, "summary section name (e.g. completed), for action=summary (omit = outline)"),
            Property("limit", Kind.INTEGER, "page size, for actions list / query (default 20)"),
            Property("offset", Kind.INTEGER, "rows to skip from the START (oldest first), 0-based, for actions list / query"),
            Property("pattern", Kind.STRING, "case-insensitive substring to search for, for action=query"),
            Property("seq", Kind.INTEGER, "the real seq of one history record, for action=read"),
        ),
        required=("action",),
    )

    def __init__(self, history: Callable[[], list[Record]]) -> None:
        """`history()` 返回当前活动路径的记录（含 Summary 检查点）。"""
        self._history = history

    # ---- action ----
    def _action_summary(self, args: dict[str, object]) -> str:
        """最新检查点（Summary 记录）原文：不给 section 是大纲；给 section 是该段全文。"""
        record = None
        summary: Summary | None = None
        for item in reversed(self._history()):
            if isinstance(item.part, Summary):
                record, summary = item, item.part
                break
        if record is None or summary is None:
            return "no compacted summary in the active history"
        text = summary.text
        blocks = _split_summary(text)
        section = arg_string(args, "section")
        if section is not None:
            wanted = section.strip().lower()
            for name, body in blocks:
                if name.lower() == wanted:
                    content = "\n".join(line for line in body if line.strip())
                    return f"[seq={record.id}] {name}\n{content}"
            raise ToolError(f"summary has no section {section!r} (sections: {', '.join(n for n, _b in blocks)})")
        lines = [
            f"[seq={record.id}] summary until={summary.until} · {len(blocks)} sections · "
            f"{len(text.splitlines())} lines · {len(text)} chars"
        ]
        for name, body in blocks:
            non_empty = [line for line in body if line.strip()]
            head = non_empty[0].strip() if non_empty else ""
            more = f" (+{len(non_empty) - 1} lines)" if len(non_empty) > 1 else ""
            lines.append(f"{name}: {_compact(head, 160)}{more}")
        return "\n".join(lines)

    def _action_list(self, args: dict[str, object]) -> str:
        """全部记录的一行式索引（按 seq 升序，分页，带总数）。"""
        history = self._history()
        offset = arg_integer(args, "offset") or 0
        limit = arg_integer(args, "limit")
        start, size, header = _page_window(len(history), offset, limit, "history")
        window = history[start : start + size]
        lines = [header] + [entry_one_line(record) for record in window]
        return "\n".join(lines)

    def _action_query(self, args: dict[str, object]) -> str:
        """内容模糊匹配（不区分大小写子串）：命中 seq + 片段，带总数（分页）。"""
        pattern = arg_string(args, "pattern")
        if not pattern:
            raise ToolError("query requires pattern")
        matches: list[tuple[Record, str]] = []
        for record in self._history():
            text = _record_text(record)
            if text and pattern.lower() in text.lower():
                matches.append((record, _match_snippet(text, pattern)))
        offset = arg_integer(args, "offset") or 0
        limit = arg_integer(args, "limit")
        start, size, header = _page_window(len(matches), offset, limit, f"query '{pattern}'")
        window = matches[start : start + size]
        lines = [header] + [_match_line(record, snippet) for record, snippet in window]
        return "\n".join(lines)

    def _action_read(self, args: dict[str, object]) -> str:
        """单条原文：seq 必须真实存在；假 seq 返回失败。"""
        seq = arg_integer(args, "seq")
        if seq is None:
            raise ToolError("read requires integer seq")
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
                case "summary":
                    return make_result(call, self._action_summary(args))
                case "list":
                    return make_result(call, self._action_list(args))
                case "query":
                    return make_result(call, self._action_query(args))
                case "read":
                    return make_result(call, self._action_read(args))
                case _:
                    raise ToolError("action must be summary | list | query | read")
        except (ToolError, ArgsError) as exc:
            return make_result(call, f"session_history failed: {exc}", failed=True)


def _full_text(record: Record) -> str:
    """单条记录的全文渲染（read 动作）。"""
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
    """紧凑 JSON 序列化（引用列表落库用）。"""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
