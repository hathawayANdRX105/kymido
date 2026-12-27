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
    """压缩策略参数：模型上下文窗口（token 粗估）、S3 保留的尾部 turn 数、内部会话轮数。"""

    window_tokens: int = 256_000
    keep_tail_turns: int = 2
    # 内部压缩会话的轮数上限：压缩阻塞 _preparing（本 turn 的输入还没进历史），
    # 会话超限即整体放弃、保住原历史不落检查点——上限是“可放弃性”的代价。
    # 默认 12：经验上足够摘要模型完成 摘要+分段+条目+commit 的完整握手。
    max_session_rounds: int = 12
    # turn 内压缩（长任务中途）：尾部保留多少 token 原文；0 表示自动取
    # window_tokens // 4。长任务是一个 turn 里反复调工具，_preparing 只在
    # turn 开始前跑一次，必须在 _modeling 前也能压缩。
    in_turn_keep_tokens: int = 0
    # goal/focus 工作跟踪：一个 focus 的工具调用预算（超了 FocusGuard 拒绝非
    # goal 调用，逼模型拆分下一个焦点），一次性 extend 最多能加多少（0..20），
    # 以及多久没调 goal 就在 system prompt 里提醒一次（工具调用数）。
    focus_budget_tools: int = 30
    focus_extend_tools: int = 20
    goal_reminder_interval: int = 12
    thresholds: Thresholds = Thresholds()


@dataclass(frozen=True, slots=True)
class ViewPlan:
    """S1/S2 的启用状态（由当前可见历史的窗口占比决定）。"""

    budget_reduce: bool = False
    snip: bool = False
