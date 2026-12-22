"""上下文压缩策略参数：窗口大小、尾部保留轮数、阈值组。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

CHARS_PER_TOKEN = 4


class Stage(StrEnum):
    """五个压缩阶段，按阈值从低到高排列。"""

    BUDGET_REDUCE = "budget_reduce"
    SNIP = "snip"
    MICROCOMPACT = "microcompact"
    CONTEXT_COLLAPSE = "context_collapse"
    AUTO_COMPACT = "auto_compact"


STAGE_COUNT = len(Stage)


@dataclass(frozen=True, slots=True)
class Thresholds:
    """各阶段的窗口占比阈值（60/70/80/90/95%）；`items()` 按阶段顺序产出。"""

    budget_reduce: float = 0.60
    snip: float = 0.70
    microcompact: float = 0.80
    context_collapse: float = 0.90
    auto_compact: float = 0.95

    def items(self) -> Iterator[tuple[Stage, float]]:
        """按 Stage 声明顺序产出 (阶段, 阈值)。"""
        for stage in Stage:
            yield stage, getattr(self, stage.value)


@dataclass(slots=True)
class Options:
    """压缩策略参数：模型上下文窗口（token 粗估）、S3 保留的尾部 turn 数。"""

    window_tokens: int = 128_000
    keep_tail_turns: int = 2
    thresholds: Thresholds = Thresholds()


@dataclass(frozen=True, slots=True)
class ViewPlan:
    """S1/S2 的启用状态（由当前可见历史的窗口占比决定）。"""

    budget_reduce: bool = False
    snip: bool = False
