"""Stage 0 策略层：窗口预算、token 粗估、窗口占比与阶段判定。

没有 tokenizer，先用「字符数 ÷ 4」近似；阈值集中在 `Thresholds` 一个结构体里。
"""

from __future__ import annotations

from collections.abc import Sequence

from g0_core.harness_types.context_options import (
    CHARS_PER_TOKEN,
    Options,
    Stage,
    Thresholds,
    ViewPlan,
)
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

from . import stage0_checkpoint as checkpoint


def estimate_tokens(text: str) -> int:
    """token 粗估：UTF-8 字节数 ÷ 4。"""
    return len(text.encode("utf-8")) // CHARS_PER_TOKEN


def required_stages(ratio: float, thresholds: Thresholds) -> list[Stage]:
    """按窗口占比给出应当启用的阶段（低阶段在前）。"""
    return [stage for stage, limit in thresholds.items() if ratio > limit]


def estimate_visible_tokens(history: Sequence[Record]) -> int:
    """估算可见记录的 token 数：检查点边界之后的内容 + 最后一条摘要。"""
    last = checkpoint.last_summary(history)
    until = last.until if last is not None else 0
    total = 0
    last_summary_text: str | None = None
    for record in history:
        if record.id <= until:
            continue
        match record.part:
            case Input(text) | Assistant(text) | Final(text):
                total += estimate_tokens(text)
            case ToolCallPart(call):
                total += estimate_tokens(call.name) + estimate_tokens(call.arguments)
            case ToolResultPart(result):
                total += estimate_tokens(result.output)
            case Summary(text=text):
                last_summary_text = text
            case Reasoning() | TurnEnd():
                continue
    if last_summary_text is not None:
        total += estimate_tokens(last_summary_text)
    return total


def visible_ratio(history: Sequence[Record], options: Options) -> float:
    """窗口占比；窗口为 0 时视为无限（返回 0，不触发压缩）。"""
    if options.window_tokens == 0:
        return 0.0
    return estimate_visible_tokens(history) / options.window_tokens


def view_plan(history: Sequence[Record], options: Options) -> ViewPlan:
    """按占比决定 S1/S2 是否启用。"""
    ratio = visible_ratio(history, options)
    return ViewPlan(
        budget_reduce=ratio > options.thresholds.budget_reduce,
        snip=ratio > options.thresholds.snip,
    )
