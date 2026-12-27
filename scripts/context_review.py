"""会话审查报告：把 sessions.db 里的「工作轨迹 + 压缩上下文 + 工具调用」摊开给人看。

用途（手动运行，不进 pytest）：
- 区分时间段：按 Summary 检查点把会话切成「压缩前 / 压缩后」（epoch 0,1,...）；
- 每个 epoch 打印逐条记录的一行式轨迹（input / assistant / tool_call / tool_result）；
- 压缩点打印：检查点全文（给下一个模型的干净上下文）、context_sections 各行
  （含校验过的引出 refs）、内部压缩会话转录（context 工具每次调用与结果，含失败）；
- 工具调用情况：按工具名统计调用数/失败数、每 epoch 分布、失败调用明细。

用法：
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 scripts/context_review.py <sessions.db> [--session ID] [--html OUT.html]

不带 --html 只打印到 stdout；带 --html 另写一个自包含的 HTML 审查页。
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g0_core.harness_types.record import (  # noqa: E402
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
from g1_harness_storage import Storage  # noqa: E402
from g1_harness_storage.codec import decode_part  # noqa: E402


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Epoch:
    """两个压缩检查点之间的一段工作轨迹。"""
    index: int
    records: list[Record] = field(default_factory=list)


@dataclass(slots=True)
class CompactionPoint:
    """一次压缩检查点：定稿、sections 与内部会话转录。"""
    seq: int
    until: int
    text: str
    sections: list[tuple[str, str, str]] = field(default_factory=list)  # (section, text, refs)
    transcript: list[Record] | None = None


@dataclass(slots=True)
class ToolStat:
    """一个工具的调用统计。"""
    name: str
    calls: int = 0
    failed: int = 0
    calls_by_epoch: dict[int, int] = field(default_factory=dict)
    failures: list[tuple[int, int, str]] = field(default_factory=list)  # (epoch, seq, output)


# ---------------------------------------------------------------------------
# 一行式渲染（与 session_history 的 entry_one_line 同精神，但审查视角更简短）
# ---------------------------------------------------------------------------


def _clip(text: str, limit: int = 160) -> str:
    """单行化并截断。"""
    one_line = " ".join(text.split())
    if len(one_line) <= limit:
        return one_line
    return one_line[:limit] + " …"


def record_line(record: Record) -> str:
    """一条记录的一行式轨迹。"""
    prefix = f"[seq={record.id}] "
    part = record.part
    match part:
        case Input(text):
            return f"{prefix}user: {_clip(text)}"
        case Assistant(text):
            return f"{prefix}assistant: {_clip(text)}"
        case Final(text):
            return f"{prefix}final: {_clip(text)}"
        case Reasoning(text):
            return f"{prefix}reasoning: {_clip(text)}"
        case ToolCallPart(call):
            return f"{prefix}calls {call.name} {_clip(call.arguments, 120)}"
        case ToolResultPart(result):
            status = "FAIL" if result.failed else "ok"
            return f"{prefix}-> {status} {_clip(result.output, 120)}"
        case TurnEnd(reason):
            return f"{prefix}end: {type(reason).__name__}"
        case Summary(until, text):
            return f"{prefix}COMPACT until={until} ({len(text)} chars)"
    return f"{prefix}(unknown)"


# ---------------------------------------------------------------------------
# 分析
# ---------------------------------------------------------------------------


def split_epochs(records: list[Record]) -> tuple[list[Epoch], list[CompactionPoint]]:
    """按 Summary 记录把历史切成 epoch，并返回压缩点列表。"""
    epochs: list[Epoch] = [Epoch(index=0)]
    points: list[CompactionPoint] = []
    for record in records:
        part = record.part
        if isinstance(part, Summary):
            points.append(CompactionPoint(seq=record.id, until=part.until, text=part.text))
            epochs.append(Epoch(index=len(epochs)))
            continue
        epochs[-1].records.append(record)
    return epochs, points


def tool_stats(records: list[Record], epochs: list[Epoch]) -> list[ToolStat]:
    """按工具名统计调用数/失败数/每 epoch 分布/失败明细。"""
    epoch_of: dict[int, int] = {}
    for epoch in epochs:
        for record in epoch.records:
            epoch_of[record.id] = epoch.index
    stats: dict[str, ToolStat] = {}
    for record in records:
        part = record.part
        if isinstance(part, ToolCallPart):
            name = part.call.name
            stat = stats.setdefault(name, ToolStat(name=name))
            stat.calls += 1
            ep = epoch_of.get(record.id, 0)
            stat.calls_by_epoch[ep] = stat.calls_by_epoch.get(ep, 0) + 1
        elif isinstance(part, ToolResultPart) and part.result.failed:
            # 结果行没有工具名：用 tool_call_id 回找 call 名。
            name = _call_name_for(records, part.result.call_id)
            stat = stats.setdefault(name, ToolStat(name=name))
            stat.failed += 1
            stat.failures.append((epoch_of.get(record.id, 0), record.id, part.result.output))
    return sorted(stats.values(), key=lambda s: (-s.calls, s.name))


def _call_name_for(records: list[Record], call_id: str) -> str:
    """按 call_id 找工具名；找不到返回 `(unknown)`。"""
    for record in records:
        part = record.part
        if isinstance(part, ToolCallPart) and part.call.id == call_id:
            return part.call.name
    return "(unknown)"


def build_report(storage: Storage, session_id: int) -> str:
    """生成一段 markdown 审查报告。"""
    records = storage.load_history(session_id)
    if not records:
        return f"session {session_id}: empty\n"
    epochs, points = split_epochs(records)
    # 压缩点补上 sections 与内部转录（按时间顺序一一对应）。
    section_rows = storage.load_context_sections(session_id)
    by_until: dict[int, list[tuple[str, str, str]]] = {}
    for row in section_rows:
        by_until.setdefault(row.until_id, []).append((row.section, row.text, row.refs))
    transcripts = storage.load_internal_transcripts(session_id)
    transcript_records = [
        [decode_part(item["kind"], item["payload"], item["tool_call_id"]) for item in json.loads(row.records)]
        for row in transcripts
    ]
    for index, point in enumerate(points):
        point.sections = by_until.get(point.until, [])
        if index < len(transcript_records):
            point.transcript = transcript_records[index]

    lines: list[str] = []
    lines.append(f"# 会话审查报告 session {session_id}")
    lines.append("")
    lines.append(f"- 记录数：{len(records)}（seq {records[0].id}..{records[-1].id}）")
    lines.append(f"- 压缩次数：{len(points)}（时间段：{' → '.join(e.index == 0 and '压缩前' or f'压缩后#{e.index}' for e in epochs)}）")
    lines.append("")

    # ---- 工具调用统计 ----
    lines.append("## 工具调用情况")
    lines.append("")
    stats = tool_stats(records, epochs)
    if not stats:
        lines.append("（没有工具调用）")
    else:
        lines.append("| 工具 | 调用 | 失败 | 每段分布 |")
        lines.append("|---|---|---|---|")
        for stat in stats:
            dist = ", ".join(f"段{ep}:{count}" for ep, count in sorted(stat.calls_by_epoch.items()))
            lines.append(f"| {stat.name} | {stat.calls} | {stat.failed} | {dist} |")
        failures = [s for s in stats if s.failures]
        if failures:
            lines.append("")
            lines.append("失败调用明细：")
            for stat in failures:
                for ep, seq, output in stat.failures:
                    lines.append(f"- 段{ep} seq={seq} {stat.name}: {_clip(output, 120)}")
    lines.append("")

    # ---- 时间段 ----
    for epoch in epochs:
        title = "压缩前" if epoch.index == 0 else f"压缩后 #{epoch.index}"
        lines.append(f"## 时间段 {epoch.index}：{title}（{len(epoch.records)} 条）")
        lines.append("")
        for record in epoch.records:
            lines.append("- " + record_line(record))
        lines.append("")
        # 该 epoch 之后的压缩点（属于这个时间段的结尾）。
        if epoch.index < len(points):
            point = points[epoch.index]
            lines.append(f"### 压缩点 seq={point.seq} until={point.until}")
            lines.append("")
            lines.append("定稿（给下一个模型的上下文）：")
            lines.append("")
            lines.append("```text")
            lines.append(point.text)
            lines.append("```")
            lines.append("")
            if point.sections:
                lines.append("context_sections（落库的结构化 section，含校验过的 refs）：")
                lines.append("")
                for section, text, refs in point.sections:
                    lines.append(f"- **{section}** refs={_clip(refs, 80)}")
                    for text_line in text.splitlines() or [""]:
                        lines.append(f"  - {_clip(text_line, 200)}")
                lines.append("")
            if point.transcript:
                lines.append("内部压缩会话转录（context 工具每次调用与结果）：")
                lines.append("")
                for part in point.transcript:
                    if isinstance(part, ToolCallPart):
                        lines.append(f"- call {part.call.name} {_clip(part.call.arguments, 180)}")
                    elif isinstance(part, ToolResultPart):
                        status = "FAIL" if part.result.failed else "ok"
                        lines.append(f"  -> {status} {_clip(part.result.output, 160)}")
                    elif isinstance(part, Assistant) and part.text.strip():
                        lines.append(f"- assistant: {_clip(part.text, 160)}")
                lines.append("")
    return "\n".join(lines)


def to_html(markdown: str) -> str:
    """把审查报告包成一个自包含、可折叠的 HTML 页（简单 <pre>，够人看）。"""
    escaped = html.escape(markdown)
    return (
        "<!doctype html><html lang=\"zh\"><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<title>会话审查报告</title>"
        "<style>body{font:14px/1.5 ui-monospace,Menlo,monospace;margin:16px;max-width:1100px}"
        "pre{white-space:pre-wrap;word-break:break-word}</style>"
        f"<pre>{escaped}</pre></body></html>\n"
    )


def main() -> int:
    """命令行入口：读库、出报告。"""
    parser = argparse.ArgumentParser(description="session context review report")
    parser.add_argument("database", help="path to sessions.db")
    parser.add_argument("--session", type=int, default=None, help="session id (default: all with history)")
    parser.add_argument("--html", default=None, help="also write a self-contained HTML report to this path")
    args = parser.parse_args()

    storage = Storage.open(args.database)
    try:
        if args.session is not None:
            session_ids = [args.session]
        else:
            # 不依赖 sessions.cwd（冒烟库的会话没有 cwd）：直接看 entries 里的 session。
            rows = storage.db.query("SELECT DISTINCT session_id FROM entries ORDER BY session_id")
            session_ids = [int(row["session_id"]) for row in rows]
        parts: list[str] = []
        for session_id in session_ids:
            parts.append(build_report(storage, session_id))
    finally:
        storage.close()
    report = "\n\n".join(parts)
    print(report)
    if args.html:
        out = Path(args.html)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(to_html(report), encoding="utf-8")
        print(f"HTML 报告写入 {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
