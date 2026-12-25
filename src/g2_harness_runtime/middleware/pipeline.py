"""扁平 pipeline 执行与默认阶段链。"""

from __future__ import annotations

from collections.abc import Callable

from g0_core.harness_types.tool_contract import Call

from .contract import CallContext, Rejected, Stage
from .focus_guard import FocusGuard
from .loop_guard import LoopGuard
from .risk_guard import RiskGuard


def run_pipeline(
    stages: tuple[Stage, ...],
    call: Call,
    ctx: CallContext,
) -> Call | Rejected:
    """扁平 pipeline：for 循环按序过阶段，任一 Rejected 短路。"""
    current = call
    for stage in stages:
        outcome = stage.run(current, ctx)
        if isinstance(outcome, Rejected):
            return outcome
        current = outcome
    return current


def default_stages(
    internal_allowlist: tuple[str, ...] | None = None,
    focus_status: Callable[[], str | None] | None = None,
) -> tuple[Stage, ...]:
    """默认阶段链：(RiskGuard, LoopGuard, FocusGuard)，顺序即执行顺序。

    focus_status 是 FocusGuard 的预算回调（返回拒绝文本或 None）；None 表示
    不做预算检查（无 toolset 的 agent / 内部会话）。
    """
    return (RiskGuard(internal_allowlist), LoopGuard(), FocusGuard(focus_status))
