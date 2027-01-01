"""g2_harness_runtime.middleware 的测试：阶段协议、RiskGuard 白名单、LoopGuard 签名去重与 dispatch 入口。"""

from __future__ import annotations

import json

from g0_core.harness_types.tool_contract import Call, Env, Parameters, Result, Risk
from g2_harness_runtime.middleware.contract import CallContext, Rejected, Stage
from g2_harness_runtime.middleware.loop_guard import LoopGuard
from g2_harness_runtime.middleware.pipeline import default_stages, run_pipeline
from g2_harness_runtime.middleware.risk_guard import RiskGuard
from g2_harness_runtime.tool_dispatch import dispatch
from g1_prompt import registry as prompt_registry


class _Counter:
    """一个可调用的计数工具：返回 `ok <n>`，第 n 次可选失败。"""

    name = "probe"
    description = "counter"
    risk = Risk.READ
    parameters = Parameters()

    def __init__(self, fail_on: set[int] | None = None) -> None:
        self.calls = 0
        self.fail_on = fail_on or set()

    def invoke(self, call: Call, env: Env) -> Result:
        """计数并按脚本决定成败。"""
        self.calls += 1
        if self.calls in self.fail_on:
            return Result(call.id, "boom", failed=True)
        return Result(call.id, f"ok {self.calls}", False)


def _ctx(internal: bool = False) -> CallContext:
    """一个测试上下文。"""
    return CallContext(session_id=1, turn_id=1, round=1, internal=internal, call_index=0)


def _call(**args: object) -> Call:
    """一次 probe 调用。"""
    return Call(id="c", name="probe", arguments=json.dumps(args))


def _call_raw(arguments: str) -> Call:
    """一次参数原文未知的 probe 调用。"""
    return Call(id="c", name="probe", arguments=arguments)


def test_risk_guard_blocks_non_allowlisted_tools_in_internal_session() -> None:
    """RiskGuard：internal 会话白名单之外的调用拒绝；主循环不拦。"""
    guard = RiskGuard(internal_allowlist=("context",))
    rejected = guard.run(Call(id="c", name="read", arguments="{}"), _ctx(internal=True))
    assert isinstance(rejected, Rejected) and "not available" in rejected.reason
    allowed = guard.run(Call(id="c", name="context", arguments="{}"), _ctx(internal=True))
    assert not isinstance(allowed, Rejected)
    outside = guard.run(Call(id="c", name="read", arguments="{}"), _ctx(internal=False))
    assert not isinstance(outside, Rejected)
    no_allowlist = RiskGuard().run(Call(id="c", name="read", arguments="{}"), _ctx(internal=True))
    assert not isinstance(no_allowlist, Rejected)


def test_loop_guard_rejects_third_successful_repeat() -> None:
    """LoopGuard：同签名成功第 3 次拒绝（窗口内最多 2 次）；不同签名不受影响。"""
    guard = LoopGuard(window=8)
    assert not isinstance(guard.run(_call(path="a"), _ctx()), Rejected)
    result = Result("c", "ok", False)
    guard.observe(_call(path="a"), result)
    assert not isinstance(guard.run(_call(path="a"), _ctx()), Rejected)
    guard.observe(_call(path="a"), result)
    # 已成功 2 次：第 3 次同签名拒绝。
    third = guard.run(_call(path="a"), _ctx())
    assert isinstance(third, Rejected) and "loop detected" in third.reason
    # 不同签名不受影响；滑出窗口的旧签名不再计数。
    assert not isinstance(guard.run(_call(path="b"), _ctx()), Rejected)
    fresh = LoopGuard(window=3)
    for _ in range(3):
        fresh.observe(_call(path="a"), result)
        fresh.observe(_call(path="b"), result)
    # 窗口 3 只保留最近 3 次（b,a,b）；a 只剩 1 次 → 放行。
    assert not isinstance(fresh.run(_call(path="a"), _ctx()), Rejected)


def test_loop_guard_failure_retry_allowance() -> None:
    """失败后的同签名重试单独计数：最多 2 次，第 3 次拒绝；成功后清零。"""
    guard = LoopGuard()
    failed = Result("c", "boom", True)
    guard.observe(_call(path="x"), failed)
    assert not isinstance(guard.run(_call(path="x"), _ctx()), Rejected)
    guard.observe(_call(path="x"), failed)
    # 已失败 2 次：第 3 次同签名拒绝。
    third = guard.run(_call(path="x"), _ctx())
    assert isinstance(third, Rejected) and "loop detected" in third.reason
    # 成功一次后失败计数清零，可再次重试。
    guard2 = LoopGuard()
    guard2.observe(_call(path="x"), failed)
    guard2.observe(_call(path="x"), Result("c", "ok", False))
    assert not isinstance(guard2.run(_call(path="x"), _ctx()), Rejected)


def test_loop_guard_normalizes_argument_order_and_counts_invalid_json() -> None:
    """同签名判定用键排序的规范 JSON；非 JSON 参数退化为原文比较。"""
    guard = LoopGuard()
    ok = Result("c", "ok", False)
    guard.observe(_call(a=1, b=2), ok)
    guard.observe(_call(b=2, a=1), ok)
    # 键序不同但签名相同：已成功 2 次，第 3 次拒绝。
    assert isinstance(guard.run(_call(a=1, b=2), _ctx()), Rejected)
    raw = LoopGuard()
    raw.observe(_call_raw("not json"), ok)
    raw.observe(_call_raw("not json"), ok)
    assert isinstance(raw.run(_call_raw("not json"), _ctx()), Rejected)


def test_pipeline_runs_stages_in_order_and_short_circuits() -> None:
    """扁平 pipeline：按列表顺序执行，任一 Rejected 立即短路（后面的阶段不再执行）。"""
    calls: list[str] = []

    class _Trace:
        """记录进入并可选拒绝的测试阶段。"""

        def __init__(self, name: str, reject: bool = False, rewrite: bool = False) -> None:
            self._name = name
            self._reject = reject
            self._rewrite = rewrite

        def run(self, call: Call, ctx: CallContext) -> Call | Rejected:
            """记录进入；可选拒绝或改写参数。"""
            calls.append(self._name)
            if self._reject:
                return Rejected(self._name)
            if self._rewrite:
                return Call(id=call.id, name=call.name, arguments=call.arguments + " ")
            return call

    first, second, third = _Trace("a", rewrite=True), _Trace("b", reject=True), _Trace("c")
    outcome = run_pipeline((first, second, third), _call(), _ctx())
    assert isinstance(outcome, Rejected) and outcome.reason == "b"
    # 顺序 a → b；b 拒绝后 c 不再执行，a 的改写结果传给了 b。
    assert calls == ["a", "b"]
    assert json.loads(_call().arguments) is not None  # sanity：签名判定仍可用
    # 全部放行：顺序执行到底。
    calls.clear()
    outcome = run_pipeline((first, third), _call(), _ctx())
    assert not isinstance(outcome, Rejected) and calls == ["a", "c"]


def test_stages_satisfy_stage_protocol_and_default_chain_order() -> None:
    """RiskGuard/LoopGuard 都是 Stage；默认链 (RiskGuard, LoopGuard) 顺序即执行顺序。"""
    chain = default_stages()
    assert isinstance(chain[0], RiskGuard) and isinstance(chain[1], LoopGuard)
    for stage in chain:
        assert isinstance(stage, Stage)
    assert not isinstance(run_pipeline(chain, _call(), _ctx()), Rejected)


def test_dispatch_short_circuits_on_rejection_without_tool_call() -> None:
    """dispatch 单一入口：阶段拒绝短路（不调工具），reason 直接回给模型。"""
    tool = _Counter()
    chain = (RiskGuard(internal_allowlist=("context",)), LoopGuard())
    result = dispatch(Call(id="c", name="read", arguments="{}"), (tool,), _ctx(internal=True), Env("."), chain)
    assert result.failed and "not available" in result.output
    assert tool.calls == 0
    # 主循环（internal=False）不拦：调用成功，LoopGuard 结果记账在 dispatch 内完成。
    ok = dispatch(_call(path="a"), (tool,), _ctx(internal=False), Env("."), chain)
    assert not ok.failed and tool.calls == 1
    # 同签名第 3 次（前两次成功已由 dispatch 记账）被 LoopGuard 拒绝。
    dispatch(_call(path="a"), (tool,), _ctx(internal=False), Env("."), chain)
    third = dispatch(_call(path="a"), (tool,), _ctx(internal=False), Env("."), chain)
    assert third.failed and "loop detected" in third.output
    assert tool.calls == 2


def test_loop_guard_and_context_edit_actions_interact() -> None:
    """LoopGuard 与 context 编排动作的交互：重写同一 section 后签名不同不算循环。"""
    from g2_harness_runtime.tool_dispatch import dispatch
    from g1_harness_tools.context.state import CompactionSessionTools, CompactionState
    from g1_harness_tools.context.tool import build_inner_tools
    from g0_core.harness_types.record import Assistant, Input, Record

    history: list[Record] = []
    for i in range(1, 7):
        part = Input(f"in {i}") if i % 2 == 1 else Assistant(f"out {i}")
        history.append(Record(id=i, parent_id=None if i == 1 else i - 1, turn_id=(i + 1) // 2, part=part))
    (tool,) = build_inner_tools(CompactionSessionTools(CompactionState(), history, 6), prompts=prompt_registry)
    stages = (LoopGuard(),)
    ctx = CallContext(session_id=0, turn_id=0, round=1, internal=True, call_index=0)
    env = Env(".")

    def call(**args: object) -> Call:
        return Call(id="c", name="context", arguments=json.dumps(args))

    def run(**args: object) -> Result:
        """走统一 dispatch（LoopGuard 记账在 dispatch 内完成）。"""
        return dispatch(call(**args), (tool,), ctx, env, stages)

    # 同一 section 同一文本连写三次：第三次被拦（签名相同）。
    assert run(action="write", section="objective", text="v1").failed is False
    assert run(action="write", section="objective", text="v1").failed is False
    third = run(action="write", section="objective", text="v1")
    assert third.failed and "loop detected" in third.output
    # 换文本（重写）签名不同：放行，不算循环。
    rewrite = run(action="write", section="objective", text="v2")
    assert rewrite.failed is False, rewrite.output
    state = tool._session_tools.state
    assert state.sections["objective"].text == "v2"
    # drop 是不同动作，签名也不同：放行（清空后可重写）。
    assert run(action="drop", section="objective").failed is False
    assert "objective" not in state.sections
