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

# 与 g1_harness_tools 的 goal / help / done 同名（stage 只按名字放行，不依赖工具实现）。
# goal 必须放行：模型要靠它切下一个焦点或 extend。help 也必须放行：超预算时模型
# 仍要能查工具用法自救——否则它会卡在「调不动、也查不到」的死角。
# done 也必须放行：预算耗尽了也要能结束会话（否则模型被卡住无法收尾）。
_GOAL_TOOL = "goal"
_HELP_TOOL = "help"
_DONE_TOOL = "done"
_ALWAYS_ALLOWED = (_GOAL_TOOL, _HELP_TOOL, _DONE_TOOL)


class FocusGuard:
    """focus 预算阶段：`status()` 有返回（拒绝文本）时拦下非 goal/help 调用。"""

    def __init__(self, status: Callable[[], str | None] | None = None) -> None:
        """status 是预算检查回调（返回拒绝文本或 None）；None 表示不做预算检查。"""
        self._status = status

    def run(self, call: Call, ctx: CallContext) -> Call | Rejected:
        """超预算时拒绝非 goal/help 调用；goal、help 与 internal 会话一律放行。"""
        if self._status is None or ctx.internal or call.name in _ALWAYS_ALLOWED:
            return call
        reason = self._status()
        if reason is None:
            return call
        return Rejected(reason)
