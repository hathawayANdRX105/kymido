"""工具调用拦截的共享契约：调用上下文、拒绝信号与阶段协议。

主循环与内部压缩会话共用；阶段实现（RiskGuard / LoopGuard）与本文件解耦，
只依赖这里的三个名字。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from g0_core.harness_types.tool_contract import Call


@dataclass(frozen=True, slots=True)
class CallContext:
    """一次工具调用的上下文：主循环与内部压缩会话共用。"""
    session_id: int
    turn_id: int
    round: int
    internal: bool
    call_index: int


@dataclass(frozen=True, slots=True)
class Rejected:
    """pipeline 阶段的拒绝信号：reason 文本回给模型。"""
    reason: str


@runtime_checkable
class Stage(Protocol):
    """pipeline 阶段协议：一个入口，可改写调用或拒绝。"""

    def run(self, call: Call, ctx: CallContext) -> Call | Rejected:
        """按序执行：返回（可改写后的）Call，或 Rejected 短路。"""
        ...
