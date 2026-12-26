"""FocusGuard 阶段：active focus 的工具调用预算用完后，拒绝非 goal 调用。

预算状态由调用方以回调注入（`status()` 返回拒绝文本或 None）——stage 本身
不碰 storage（与 RiskGuard / LoopGuard 同风格）。主循环的 status 在
scheduler 里构造：读 segments 的 active focus 声明 + agent 的当前记录，数
声明之后的工作型工具调用；超预算返回「必须拆分焦点 / 可 extend 一次」的提示。
goal 工具自己永远放行（要能 finish / focus 下一个 / extend）。
"""

from __future__ import annotations

from collections.abc import Callable

from g0_core.harness_types.tool_contract import Call

from .contract import CallContext, Rejected

# 与 g1_harness_tools.goal_tool.GOAL_NAME 同值（g2 可以直接 import g1，但
# stage 只按名字放行，不依赖 goal 工具的实现）。
_GOAL_TOOL = "goal"


class FocusGuard:
    """focus 预算阶段：`status()` 有返回（拒绝文本）时拦下非 goal 调用。"""

    def __init__(self, status: Callable[[], str | None] | None = None) -> None:
        """status 是预算检查回调（返回拒绝文本或 None）；None 表示不做预算检查。"""
        self._status = status

    def run(self, call: Call, ctx: CallContext) -> Call | Rejected:
        """超预算时拒绝非 goal 调用；goal 自己与 internal 会话一律放行。"""
        if self._status is None or ctx.internal or call.name == _GOAL_TOOL:
            return call
        reason = self._status()
        if reason is None:
            return call
        return Rejected(reason)
