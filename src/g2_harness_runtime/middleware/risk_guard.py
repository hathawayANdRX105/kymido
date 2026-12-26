"""RiskGuard 阶段：internal 会话的白名单校验。"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import Call

from .contract import CallContext, Rejected


class RiskGuard:
    """风险与白名单阶段：internal 会话只允许白名单工具，其余一律拒绝。

    白名单以工具名集合表达（一般传 INNER_TOOL_NAMES）；None 表示不做白名单
    校验（主循环的工具集已由 ToolsetSpec 决定，Risk 级别上 read/write 都是
    显式声明的行为，不再单独拦截）。
    """

    def __init__(self, internal_allowlist: tuple[str, ...] | None = None) -> None:
        """internal_allowlist 是内部会话可用工具名；None 表示不做白名单校验。"""
        self._internal_allowlist = frozenset(internal_allowlist) if internal_allowlist is not None else None

    def run(self, call: Call, ctx: CallContext) -> Call | Rejected:
        """internal 会话里白名单之外的调用直接拒绝。"""
        if ctx.internal and self._internal_allowlist is not None and call.name not in self._internal_allowlist:
            return Rejected(f"tool {call.name} is not available in the internal session")
        return call
