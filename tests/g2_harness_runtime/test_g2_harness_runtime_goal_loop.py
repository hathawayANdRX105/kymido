"""goal 工具接入主循环的测试：gate 解锁的工具有效、goal(complete) 完成协议、
focus 预算 FocusGuard、goal 条件提醒、压缩 prompt 的 goal/focus 状态块。"""

from __future__ import annotations

import json

from g0_core.harness_types.context_options import Options
from g0_core.harness_types.model_contract import ModelCallError, Request, Response
from g0_core.harness_types.record import Assistant, Completed, Control, Input, Observer, Record, ToolResultPart
from g0_core.harness_types.tool_contract import Call, Env, Parameters, Result, Risk
from g1_harness_storage import Storage
from g1_harness_tools.goal import focus_budget_reason
from g2_harness_runtime.agent_loop import Agent
from g2_harness_runtime.scheduler import build_default_toolset_spec
from g1_prompt import registry as prompt_registry


class _ScriptModel:
    """按脚本返回响应；记录收到的请求。"""

    def __init__(self, steps: list[Response]) -> None:
        self.steps = list(steps)
        self.index = 0
        self.requests: list[Request] = []

    def request(self, value: Request) -> Response:
        """记录请求并返回下一步响应；脚本耗尽抛 Failed。"""
        self.requests.append(value)
        if self.index >= len(self.steps):
            raise ModelCallError("Failed")
        step = self.steps[self.index]
        self.index += 1
        return step


class _EchoTool:
    """一个占位的 bash 工具：返回 ok（用于数 focus 预算里的工作型调用）。"""

    name = "bash"
    description = "echo"
    risk = Risk.WRITE
    parameters = Parameters()

    def invoke(self, call: Call, env: Env) -> Result:
        """返回 ok 结果。"""
        return Result(call.id, "ok", False)


def _call(call_id: str, **args: object) -> Call:
    """构造一次 goal 工具调用。"""
    return Call(id=call_id, name="goal", arguments=json.dumps(args))


def _done(call_id: str) -> Call:
    """构造一次 goal(action="done") 调用（关闭目标）。"""
    return Call(id=call_id, name="goal", arguments='{"action":"done"}')


def _final(text: str = "report") -> Response:
    """无目标时的最终回复：stop + 可见正文。"""
    return Response(text, finish_reason="stop")


def _bash(call_id: str) -> Call:
    """构造一次 bash 工具调用（command 唯一，避免触发 LoopGuard 的同签名去重）。"""
    return Call(id=call_id, name="bash", arguments=json.dumps({"command": f"echo {call_id}"}))


def _agent(storage: Storage, options: Options | None = None) -> Agent:
    """带默认 toolset spec（goal + session_history + FocusGuard）的 Agent。"""
    agent = Agent(1)
    agent.storage = storage
    agent.context_options = options if options is not None else Options()
    agent.toolset_spec = build_default_toolset_spec(1, storage, options=agent.context_options, records=lambda: agent.records)
    return agent


def _results(agent: Agent) -> list[Result]:
    """会话里全部工具结果（按记录顺序）。"""
    return [record.part.result for record in agent.records if isinstance(record.part, ToolResultPart)]


def test_gate_unlocked_goal_tool_is_dispatched(tmp_path) -> None:
    """gate 解锁的 goal 工具能被真正派发（不是 tool not found）。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        agent = _agent(storage)
        model = _ScriptModel([
            Response("", tool_calls=(_call("g1", action="set", title="main goal"),)),
            Response("", tool_calls=(_call("g2", action="done"),)),
            _final("report"),
        ])
        reason = agent.run(model, [_EchoTool()], "hi", Observer(), Control(), Env("."))
        assert isinstance(reason, Completed)
        outputs = [result.output for result in _results(agent)]
        assert any("target set" in output for output in outputs)
        assert not any("tool not found" in output for output in outputs)
        # 第一请求的工具表里有 goal。
        names = [tool.name for tool in model.requests[0].tools]
        assert "goal" in names and "done" not in names
    finally:
        storage.close()


def test_goal_complete_terminates_turn_and_closes_goal_and_focus(tmp_path) -> None:
    """goal(done) 收尾 target/focus 后，stop + 正文定稿，turn 收尾 completed。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        agent = _agent(storage)
        model = _ScriptModel([
            Response("", tool_calls=(_call("g1", action="set", title="main goal"),)),
            Response("", tool_calls=(_call("g2", action="focus_next", title="sub task"),)),
            Response("", tool_calls=(_call("g3", action="done"),)),
            _final("final report"),
        ])
        reason = agent.run(model, [_EchoTool()], "hi", Observer(), Control(), Env("."))
        assert isinstance(reason, Completed)
        rows = storage.load_segments(1)
        assert any(row.item_type == "goal" and "[done]" in row.text for row in rows)
        assert any(row.item_type == "focus" and "[done]" in row.text for row in rows)
        # goal(done) 不带字段，先 set 再 done 关闭，再 stop 定稿。
        model2 = _ScriptModel([
            Response("", tool_calls=(_call("g4", action="set", title="second"),)),
            Response("", tool_calls=(_call("g5", action="done"),)),
            _final("ok"),
        ])
        agent2 = _agent(storage)
        agent2.id = 2
        reason2 = agent2.run(model2, [_EchoTool()], "hi", Observer(), Control(), Env("."))
        assert isinstance(reason2, Completed)
    finally:
        storage.close()


def test_focus_budget_guard_blocks_then_new_focus_resets(tmp_path) -> None:
    """focus 预算：超预算的非 goal 调用被 FocusGuard 拒绝；换 focus 重置计数。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    options = Options(focus_budget_tools=1)
    try:
        agent = _agent(storage, options)
        model = _ScriptModel([
            Response("", tool_calls=(_call("g1", action="set", title="main goal"),)),
            Response("", tool_calls=(_call("g2", action="focus_next", title="f1"),)),
            Response("", tool_calls=(_bash("b1"),)),  # used 1 <= 1：放行
            Response("", tool_calls=(_bash("b2"),)),  # used 2 > 1：拒绝
            Response("", tool_calls=(_call("g3", action="focus_next", title="f2"),)),  # 新 focus：重置
            Response("", tool_calls=(_bash("b3"),)),  # used 1 <= 1：放行
            Response("", tool_calls=(_call("g4", action="done"),)),
            _final("report"),
        ])
        reason = agent.run(model, [_EchoTool()], "hi", Observer(), Control(), Env("."))
        assert isinstance(reason, Completed)
        results = {result.call_id: result for result in _results(agent)}
        assert results["b1"].failed is False
        assert results["b2"].failed and "focus budget exhausted" in results["b2"].output
        assert results["g3"].failed is False and "focus set" in results["g3"].output
        assert results["b3"].failed is False
    finally:
        storage.close()


def test_goal_reminder_only_when_goal_not_recently_used(tmp_path) -> None:
    """条件提醒：纯对话首请求不提醒；发生过工具调用且没调过 goal 才提醒；刚调过 goal 后（间隔内）不提醒。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        agent = _agent(storage)
        model = _ScriptModel([
            Response("", tool_calls=(_bash("b1"),)),
            Response("", tool_calls=(_call("g1", action="set", title="main goal"),)),
            Response("", tool_calls=(_call("g2", action="done"),)),
            _final("report"),
        ])
        reason = agent.run(model, [_EchoTool()], "hi", Observer(), Control(), Env("."))
        assert isinstance(reason, Completed)
        # 首请求：纯输入、没有任何工具调用 → 不提醒（简单对话不需要 goal）。
        assert "Work tracking with the `goal` tool" not in model.requests[0].system
        # 第二次请求：已经有一次 bash 工具调用、还没调过 goal → 提醒。
        assert "Work tracking with the `goal` tool" in model.requests[1].system
        # 第三次请求：刚调过 goal（set）→ 不再提醒。
        assert "Work tracking with the `goal` tool" not in model.requests[2].system
    finally:
        storage.close()


def test_focus_budget_reason_ignores_goal_calls_and_no_active_focus(tmp_path) -> None:
    """focus_budget_reason：没有 active focus 不限；goal 自己的调用不计入预算。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        from g0_core.harness_types.record import Record, ToolCallPart

        tool = __import__("g1_harness_tools.goal", fromlist=["GoalTool"]).GoalTool(storage, 1, prompts=prompt_registry)
        records: list[Record] = []
        seq = 1

        def record(call: Call) -> None:
            nonlocal seq
            records.append(Record(id=seq, parent_id=seq - 1 if seq > 1 else None, turn_id=1, part=ToolCallPart(call)))
            seq += 1

        record(_call("g1", action="set", title="main goal"))
        record(_call("g2", action="focus_next", title="f1"))  # start = 它的 seq（2）
        tool.invoke(records[-2].part.call, Env("."))
        tool.invoke(records[-1].part.call, Env("."))
        assert focus_budget_reason(storage, 1, records, 1, prompts=prompt_registry) is None  # used 0
        record(_bash("b1"))
        assert focus_budget_reason(storage, 1, records, 1, prompts=prompt_registry) is None  # used 1 <= 1
        record(_call("g3", action="show"))  # goal 调用不计
        assert focus_budget_reason(storage, 1, records, 1, prompts=prompt_registry) is None
        record(_bash("b2"))
        reason = focus_budget_reason(storage, 1, records, 1, prompts=prompt_registry)
        assert reason is not None and "focus budget exhausted" in reason
    finally:
        storage.close()


def test_inner_prompt_carries_goal_focus_state_block() -> None:
    """压缩 prompt 的 goal/focus 状态块：有 goal_state 时加入并提醒未完成工作要带进交接。"""
    from g2_harness_runtime.compaction_session import _inner_prompt

    state = "target: target[active] main | brief\n* [active] sub"
    prompt = _inner_prompt("rendered", "instr", (), "", state)
    assert "CURRENT GOAL/FOCUS STATE" in prompt and "* [active] sub" in prompt
    assert "do not drop it" in prompt
    assert "CURRENT GOAL/FOCUS STATE" not in _inner_prompt("rendered", "instr", (), "", "")


def test_session_history_unlocked_after_compaction_is_dispatched(tmp_path) -> None:
    """压缩（records 里有 Summary）后 session_history 解锁且能被 dispatch 到（不是 tool not found）。"""
    from g0_core.harness_types.record import Assistant, Input, Summary

    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        agent = _agent(storage)
        # 放一段历史 + 一条 Summary 检查点：last_summary(...) 非 None → FLAG_COMPACTED 为真。
        agent.append(1, Input("task"))
        agent.append(1, Assistant("did something"))
        agent.append(1, Summary(until=2, text="Objective\ndo the task"))
        model = _ScriptModel([
            Response("", tool_calls=(Call(id="s1", name="session_history", arguments='{"action": "summary"}'),)),
            _final("report"),
        ])
        reason = agent.run(model, [_EchoTool()], "hi", Observer(), Control(), Env("."))
        assert isinstance(reason, Completed)
        names = [tool.name for tool in model.requests[0].tools]
        assert "session_history" in names
        outputs = [result.output for result in _results(agent)]
        assert not any("tool not found" in output for output in outputs)
        assert any("no committed" in output or "objective" in output.lower() for output in outputs)
    finally:
        storage.close()


def test_goal_reminder_lists_recent_focuses_from_storage(tmp_path) -> None:
    """reminder 从 storage 的 segments 取最近 focus 行并列出（含 id/状态/标题）。"""
    from g1_harness_tools.goal import GoalTool

    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        env = Env(".")
        assert GoalTool(storage, 1, prompts=prompt_registry).invoke(_call("f0", action="focus_next", title="earlier work"), env).failed is False
        agent = _agent(storage)
        model = _ScriptModel([_final("report")])
        reason = agent.run(model, [_EchoTool()], "hi", Observer(), Control(), env)
        assert isinstance(reason, Completed)
        system = model.requests[0].system
        assert "Recent focuses" in system and "focus#1 active: earlier work" in system
    finally:
        storage.close()


def test_declared_projection_keeps_cancelled_and_done_segments(tmp_path) -> None:
    """取消/完成之后，目标与焦点作为封闭段仍进入声明投影（不会因为不再是 active 就消失）。"""
    from g1_harness_tools.goal import GoalTool as _Goal

    def run_case(actions: list[tuple[str, dict[str, object]]]) -> str:
        storage = Storage.open(str(tmp_path / f"{len(actions)}-{actions[-1][0]}.db"))
        try:
            storage.append_turn(1, [Record(id=1, parent_id=None, turn_id=1, part=Input("t"))])
            env = Env(".")
            tool = _Goal(storage, 1, prompts=prompt_registry)
            for index, (action, extra) in enumerate(actions):
                if action == "done":
                    assert tool.invoke(_done(f"c{index}"), env).failed is False
                else:
                    assert tool.invoke(_call(f"c{index}", action=action, **extra), env).failed is False
            declared = _load_declared_segments(storage, 1, 1, 10)
            return " ".join(d.note for d in declared)
        finally:
            storage.close()

    from g2_harness_runtime.agent_loop import _load_declared_segments

    cancelled = run_case([("set", {"title": "T"}), ("focus_next", {"title": "F"}), ("cancel", {})])
    assert "[cancelled]" in cancelled and "T" in cancelled and "F" in cancelled
    done = run_case([("set", {"title": "T"}), ("focus_next", {"title": "F"}), ("done", {})])
    assert "[done]" in done and "T" in done and "F" in done
