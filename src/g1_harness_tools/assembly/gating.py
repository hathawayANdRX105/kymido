"""工具门控：按状态条件决定一个工具是否进入本 turn 的工具集。

`ToolGate` 是声明式的解锁规则：`requires` 指向一组 feature flag 名，全部满足才
放行。`ToolsetSpec` 持有基础工具与门控规则；`resolve` 在每个 turn 组装工具时
求值，`flags` 由调用方按当前会话状态渲染（例如 `last_summary(history) is not
None` → `compacted`）。内部会话的临时替换不走门控：它直接换掉整个 spec
（见 g2_harness_runtime.compaction_session）。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from g0_core.harness_types.tool_contract import Tool

# 稳定的 feature flag 名：gating 规则与渲染方都用这里的声音。
FLAG_COMPACTED = "compacted"
FLAG_COMPACTION_TOOLING = "compaction_tooling"


@dataclass(frozen=True, slots=True)
class ToolGate:
    """一个工具的解锁门：`requires` 里的 flag 全部为真才放行。

    `config_key` 预留功能开关位（如 compaction_tooling 的配置关闭）；None 表示
    没有配置开关，只看运行时 flags。
    """

    name: str
    requires: frozenset[str] = frozenset()
    config_key: str | None = None

    def unlocked(self, flags: Mapping[str, bool], config: Mapping[str, bool] | None = None) -> bool:
        """当前 flags（与可选配置开关）下该工具是否解锁。"""
        if self.config_key is not None:
            if config is not None and not config.get(self.config_key, True):
                return False
        return all(flags.get(flag, False) for flag in self.requires)


@dataclass(frozen=True, slots=True)
class ToolsetSpec:
    """带门控的工具集声明：基础工具 + 额外工具 + 各自的门控规则。

    `resolve` 是纯函数：同一个 spec 在不同 flags 下得到不同工具集，spec 本身
    不变。gates 里没有条目的工具默认放行。`middlewares` 是每次工具调用的拦截
    阶段链（扁平 pipeline，类型为任意序列：阶段实现在 g2_harness_runtime.middleware，
    g1 层不 import g2 的东西，链的组装由 g2 侧承担，见 scheduler）；None 表示
    由 g2 侧组装默认链。内部会话的临时替换不走门控：它直接换掉整个 spec
    （见 g2_harness_runtime.compaction_session）。
    """

    tools: tuple[Tool, ...]
    extra_tools: tuple[Tool, ...] = ()
    gates: tuple[ToolGate, ...] = field(default_factory=tuple)
    middlewares: Sequence[Any] | None = None

    def resolve(
        self,
        flags: Mapping[str, bool],
        config: Mapping[str, bool] | None = None,
    ) -> tuple[Tool, ...]:
        """按 flags 求值门控，返回本 turn 暴露的工具（保持声明顺序）。"""
        gate_by_name = {gate.name: gate for gate in self.gates}
        resolved: list[Tool] = []
        for tool in (*self.tools, *self.extra_tools):
            gate = gate_by_name.get(tool.name)
            if gate is not None and not gate.unlocked(flags, config):
                continue
            resolved.append(tool)
        return tuple(resolved)


def resolve_turn_tools(spec: ToolsetSpec | None, tools: Sequence[Tool], flags: Mapping[str, bool]) -> tuple[Tool, ...]:
    """turn 组装入口：静态工具全量保留，spec 的额外工具按门控过滤后追加。

    静态 `tools`（无门控声明）始终可用；spec 只贡献额外工具及其解锁规则，
    两者按「静态在前、额外在后、各自保持声明顺序」合并。
    """
    if spec is None:
        return tuple(tools)
    resolved = list(tools)
    resolved.extend(spec.resolve(flags))
    return tuple(resolved)
