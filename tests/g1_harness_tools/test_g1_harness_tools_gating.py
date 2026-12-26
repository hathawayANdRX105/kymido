"""g1_harness_tools.assembly.gating 的测试：ToolGate 求值、ToolsetSpec 解析与 resolve_turn_tools。"""

from g0_core.harness_types.tool_contract import Call, Env, Parameters, Result, Risk
from g1_harness_tools.assembly.gating import (
    FLAG_COMPACTED,
    FLAG_COMPACTION_TOOLING,
    ToolGate,
    ToolsetSpec,
    resolve_turn_tools,
)


class _Stub:
    """满足 Tool 契约的最小桩工具。"""

    def __init__(self, name: str) -> None:
        self.name = name
        self.description = "stub"
        self.risk = Risk.READ
        self.parameters = Parameters()

    def invoke(self, call: Call, env: Env) -> Result:
        """桩工具不执行实际动作。"""
        return Result(call.id, "", False)


def test_tool_gate_requires_all_flags() -> None:
    """requires 里的 flag 全真才解锁，配置开关关闭时一律拒绝。"""
    """ToolGate: requires 全部满足才解锁；config 开关关闭时拒绝。"""
    gate = ToolGate(name="plan", requires=frozenset({FLAG_COMPACTED, FLAG_COMPACTION_TOOLING}), config_key="compaction_tooling")
    assert gate.unlocked({FLAG_COMPACTED: True, FLAG_COMPACTION_TOOLING: True}) is True
    assert gate.unlocked({FLAG_COMPACTED: True}) is False
    assert gate.unlocked({FLAG_COMPACTED: False, FLAG_COMPACTION_TOOLING: True}) is False
    assert gate.unlocked({FLAG_COMPACTED: True, FLAG_COMPACTION_TOOLING: True}, config={"compaction_tooling": False}) is False
    assert gate.unlocked({}, config=None) is False


def test_toolset_spec_resolves_gated_extra_tools_in_order() -> None:
    """spec 解析保持声明顺序：基础工具全量，extra 按门控过滤。"""
    base = (_Stub("read"), _Stub("write"))
    extra = (_Stub("plan"), _Stub("session_history"))
    spec = ToolsetSpec(
        tools=base,
        extra_tools=extra,
        gates=(
            ToolGate(name="plan", requires=frozenset({FLAG_COMPACTION_TOOLING})),
            ToolGate(name="session_history", requires=frozenset({FLAG_COMPACTED})),
        ),
    )
    both = spec.resolve({FLAG_COMPACTED: True, FLAG_COMPACTION_TOOLING: True})
    assert [tool.name for tool in both] == ["read", "write", "plan", "session_history"]
    only_history = spec.resolve({FLAG_COMPACTED: True})
    assert [tool.name for tool in only_history] == ["read", "write", "session_history"]
    none_gated = spec.resolve({})
    assert [tool.name for tool in none_gated] == ["read", "write"]


def test_resolve_turn_tools_merges_static_and_gated() -> None:
    """没有 spec 时静态工具表原样放行；有 spec 时静态全量保留、额外工具按门控追加。"""
    tools = (_Stub("read"), _Stub("write"))
    assert resolve_turn_tools(None, tools, {}) == tools
    spec = ToolsetSpec(tools=(), extra_tools=(_Stub("plan"), _Stub("session_history")), gates=(ToolGate(name="session_history", requires=frozenset({FLAG_COMPACTED})),))
    assert [t.name for t in resolve_turn_tools(spec, tools, {FLAG_COMPACTED: True})] == ["read", "write", "plan", "session_history"]
    assert [t.name for t in resolve_turn_tools(spec, tools, {})] == ["read", "write", "plan"]
