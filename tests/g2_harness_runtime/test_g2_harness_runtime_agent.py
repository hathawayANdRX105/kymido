"""g2_harness_runtime.agent_loop：状态机循环、完成协议、瞬断重试、压缩与记录持久化。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from g0_core.harness_types.model_contract import (
    ModelCallError,
    Request,
    Response,
    Response as ModelResponse,
)
from g0_core.harness_types.record import (
    AgentState,
    Assistant,
    Cancelled,
    Completed,
    Control,
    Failed,
    Final,
    FinalMissing,
    Input,
    Observer,
    Record,
    Summary,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Kind,
    Parameters,
    Property,
    Result,
    Risk,
)
from g1_harness_storage import Storage
from g1_harness_storage.checkpoint.store import Query, Store as CheckpointStore
from g1_harness_storage.checkpoint.types import Config as CheckpointConfig
from g1_prompt import Prompt, PromptRenderError, default_text
from g0_core.harness_types.state import View as StateView
from g2_harness_runtime import checkpointing
from g2_harness_runtime.agent_loop import Agent, AgentError, _replace_record
from g2_harness_runtime.completion import MAX_TRANSIENT_RETRIES
from g2_harness_runtime.reminders import reminder_empty_reply, reminder_goal_open


# ---- 辅助替身 ----


class ScriptModel:
    """按脚本依次返回响应或抛错误；记录收到的请求与 sink 观测到的增量。"""

    def __init__(self, steps: list[Any]) -> None:
        self.steps = list(steps)
        self.index = 0
        self.requests: list[Request] = []
        self.reminders = 0
        self.resets = 0
        self.finals = 0
        self.texts = 0
        self.reasonings = 0
        self.last_text = ""
        self.closed_requests = 0
        self.failure: ModelCallError | None = None

    def request(self, value: Request) -> ModelResponse:
        self.requests.append(value)
        if value.reminder is not None:
            self.reminders += 1
        if len(value.tools) == 0:
            self.closed_requests += 1
        if self.index >= len(self.steps):
            raise ModelCallError("Failed")
        step = self.steps[self.index]
        self.index += 1
        if isinstance(step, ModelCallError):
            if value.sink is not None:
                value.sink(("text", "discarded partial"))
            self.failure = step
            raise step
        return step


class Recorder:
    """收集 Observer 回调：增量与工具事件。"""

    def __init__(self) -> None:
        self.deltas: list[tuple[str, Any]] = []
        self.tools: list[tuple[str, Any]] = []
        self.resets = 0
        self.finals = 0
        self.texts = 0
        self.reasonings = 0
        self.last_text = ""

    def observer(self) -> Observer:
        return Observer(on_delta=self._on_delta, on_tool=self._on_tool)

    def _on_delta(self, delta: tuple[str, Any]) -> None:
        self.deltas.append(delta)
        kind, value = delta
        if kind == "attempt_reset":
            self.resets += 1
        elif kind == "final":
            self.finals += 1
        elif kind == "text":
            self.texts += 1
            self.last_text = str(value)
        elif kind == "reasoning":
            self.reasonings += 1

    def _on_tool(self, value: tuple[str, Any]) -> None:
        self.tools.append(value)


class CounterTool:
    name = "write"
    description = ""
    risk = Risk.WRITE
    parameters = Parameters()

    def __init__(self) -> None:
        self.called = 0

    def invoke(self, call: Call, env: Env) -> Result:
        self.called += 1
        return Result(call.id, "ok", False)


class FlipTool:
    name = "bash"
    description = ""
    risk = Risk.WRITE
    parameters = Parameters()

    def __init__(self) -> None:
        self.cancel_flag = False

    def invoke(self, call: Call, env: Env) -> Result:
        self.cancel_flag = True
        return Result(call.id, "ok", False)


def _env() -> Env:
    return Env(".")


def _complete(call_id: str = "complete", arguments: str = "{}") -> Call:
    """目标收尾调用：goal(action="done")（任务关闭后再由 stop+正文定稿）。"""
    return Call(call_id, "goal", arguments if arguments != "{}" else '{"action":"done"}')


def _goal_agent(tmp_path: Path):
    """建一个挂了真 Storage 与 goal 工具的 Agent（目标打开状态由真工具写）。"""
    from g1_harness_tools.goal import GoalTool
    from g1_harness_tools.assembly.gating import ToolsetSpec
    from g2_harness_runtime.middleware.pipeline import default_stages
    from g2_harness_runtime.scheduler import build_default_toolset_spec

    storage = Storage.open(str(tmp_path / "sessions.db"))
    agent = Agent(1)
    agent.storage = storage
    agent.toolset_spec = build_default_toolset_spec(1, storage, None, lambda: agent.records)
    return storage, agent

def run_turn(
    agent: Agent,
    model: ScriptModel,
    tools: list[Any] | None = None,
    text: str = "hi",
    recorder: Recorder | None = None,
    control: Control | None = None,
):
    """在测试里同步跑一个 turn（观察者、控制位、env 用默认值）。"""
    return agent.run(model, tools or [], text, recorder.observer() if recorder else Observer(), control or Control(), _env())


# ---- 状态机 ----


def test_run_records_reasoning_and_skips_empty_assistant() -> None:
    """空正文的 reasoning 响应只落盘 reasoning，不落空 assistant；stop + 正文收尾 completed。"""
    script = ScriptModel(
        [
            Response("", reasoning="think", finish_reason="stop"),
            Response("report", finish_reason="stop"),
        ]
    )
    agent = Agent(1)
    reason = run_turn(agent, script)
    assert isinstance(reason, Completed)
    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "Reasoning", "Final", "TurnEnd"]
    assert agent.records[2].part == Final("report")


def test_reasoning_echo_in_content_is_not_resent_as_text() -> None:
    """思考回声被抑制时不重复发 text；下一次有可见正文的 stop 定稿成 Final。"""
    recorder = Recorder()
    script = ScriptModel(
        [Response("thought", reasoning="thought", tool_calls=(Call("c1", "write", "{}"),)),
         Response("report", finish_reason="stop")]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, [CounterTool()], text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.texts == 0
    assert recorder.reasonings == 1
    assert recorder.finals == 1
    kinds = [type(r.part).__name__ for r in agent.records]
    # 工具轮的正文（回声）落 Assistant 用于回放，不向用户发 text；最终回复是 Final。
    assert kinds == ["Input", "Reasoning", "Assistant", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
    assert agent.records[5].part == Final("report")


def test_reasoning_deltas_are_forwarded_live_and_not_repeated_on_flush() -> None:
    """思考增量送达 sink 时立即转发（界面才能实时播报），收尾 flush 不重发整段。"""

    class StreamingModel:
        def request(self, value: Request) -> ModelResponse:
            assert value.sink is not None
            value.sink(("reasoning", "思"))
            value.sink(("reasoning", "考"))
            return Response("report", reasoning="思考", finish_reason="stop")

    recorder = Recorder()
    agent = Agent(1)
    reason = run_turn(agent, StreamingModel(), recorder=recorder)  # type: ignore[arg-type]
    assert isinstance(reason, Completed)
    assert [v for k, v in recorder.deltas if k == "reasoning"] == ["思", "考"]


def test_reasoning_echo_failure_does_not_release_text() -> None:
    """终局失败不补发中间回声正文（它不是最终回复）。"""
    recorder = Recorder()
    script = ScriptModel([Response("thought", reasoning="thought", tool_calls=(Call("c1", "write", "{}"),)), ModelCallError("Failed")])
    agent = Agent(1)
    reason = run_turn(agent, script, [CounterTool()], recorder=recorder)
    assert isinstance(reason, Failed)
    assert recorder.texts == 0
    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "Reasoning", "Assistant", "ToolCallPart", "ToolResultPart", "TurnEnd"]


def test_reasoning_echo_report_replaces_candidate_silently() -> None:
    """回声正文被更好的报告替换时不补发：工具轮的回声不进正文，后续 stop+正文定稿。"""
    recorder = Recorder()
    script = ScriptModel(
        [Response("thought", reasoning="thought", tool_calls=(Call("c1", "write", "{}"),)),
         Response("report", finish_reason="stop")]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, [CounterTool()], text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.texts == 0
    assert recorder.finals == 1
    finals = [r.part for r in agent.records if isinstance(r.part, Final)]
    assert finals == [Final("report")]


def test_reasoning_echo_suppression_only_fires_within_same_attempt() -> None:
    """抑制只在同一次尝试内生效：工具轮回声不进正文，下一轮同形正文定稿。"""
    recorder = Recorder()
    script = ScriptModel(
        [Response("thought", reasoning="thought", tool_calls=(Call("c1", "write", "{}"),)),
         Response("thought", finish_reason="stop")]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, [CounterTool()], text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.texts == 0
    assert recorder.finals == 1
    finals = [r.part for r in agent.records if isinstance(r.part, Final)]
    assert finals == [Final("thought")]


def test_run_model_failure_appends_turn_end() -> None:
    """模型失败也写 turn_end；只保留 input 与 turn_end 两条记录。"""
    agent = Agent(1)
    reason = run_turn(agent, ScriptModel([]))
    assert isinstance(reason, Failed)
    assert [type(r.part).__name__ for r in agent.records] == ["Input", "TurnEnd"]
    assert agent.records[-1].part == TurnEnd(Failed("Failed"))


def test_run_model_failure_keeps_error_detail() -> None:
    """ModelCallError 的细节与 kind 不同时，Failed 的消息保留细节。"""
    agent = Agent(1)
    reason = run_turn(
        agent,
        ScriptModel([ModelCallError("Failed", "upstream HTTP 400: reasoning_effort unsupported")]),
    )
    assert isinstance(reason, Failed)
    assert reason.message == "Failed: upstream HTTP 400: reasoning_effort unsupported"
    assert agent.records[-1].part == TurnEnd(Failed("Failed: upstream HTTP 400: reasoning_effort unsupported"))


def test_state_machine_tool_roundtrip_completes() -> None:
    """普通工具调用往返后，done 与正文同响应收尾 completed，记录顺序与序号链完整。"""
    tool = CounterTool()
    script = ScriptModel(
        [
            Response("calling", tool_calls=(Call("c1", "write", "{}"),)),
            Response("done", finish_reason="stop"),
        ]
    )
    agent = Agent(1)
    assert agent.state is AgentState.IDLE
    turn_id = agent.begin_turn()
    with pytest.raises(AgentError):
        agent.begin_turn()
    assert agent.state is AgentState.PREPARING

    reason = run_turn(agent, script, [tool], "hi")
    assert isinstance(reason, Completed)
    agent.finish_turn(reason)
    assert agent.state is AgentState.IDLE and agent.active_turn is None
    assert agent.last_outcome == Completed()

    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "Assistant", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
    assert agent.records[4].part == Final("done")
    assert tool.called == 1
    for index, record in enumerate(agent.records):
        assert record.id == index + 1
        assert record.parent_id == (None if index == 0 else index)
    assert turn_id == 1


def test_cancel_during_tooling_and_archived_state() -> None:
    """工具执行时置取消位：本轮 tooling 走完，下一轮 modeling 进 cancelling→persisting 并以 cancelled 收尾。"""
    tool = FlipTool()
    script = ScriptModel([Response("calling", tool_calls=(Call("c1", "bash", "{}"),))])
    agent = Agent(1)
    reason = run_turn(agent, script, [tool], "hi", control=Control(cancelled=lambda: tool.cancel_flag))
    assert isinstance(reason, Cancelled)
    assert [type(r.part).__name__ for r in agent.records] == ["Input", "Assistant", "ToolCallPart", "ToolResultPart", "TurnEnd"]

    agent.finish_turn(reason)
    agent.set_archived(True)
    assert agent.state is AgentState.ARCHIVED
    blocked = run_turn(agent, script, [], "while archived")
    assert isinstance(blocked, Failed)
    assert agent.state is AgentState.ARCHIVED
    agent.set_archived(False)
    assert agent.state is AgentState.IDLE


def test_cancel_before_input_produces_no_records() -> None:
    """取消发生在写入记录前：不产生空 turn（没有 input 也没有 turn_end）。"""
    agent = Agent(1)
    reason = run_turn(agent, ScriptModel([]), text="cancelled before input", control=Control(cancelled=lambda: True))
    assert isinstance(reason, Cancelled)
    assert agent.records == []


# ---- 回复完成协议（stop + 正文 + 目标优先） ----


def test_protocol_stop_with_text_finalizes_directly() -> None:
    """无目标时 stop + 可见正文就是最终回复：一次到位，只交付 final。"""
    recorder = Recorder()
    script = ScriptModel([Response("final answer", finish_reason="stop")])
    agent = Agent(1)
    reason = run_turn(agent, script, text="hi", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.finals == 1 and recorder.texts == 0
    assert [r.part for r in agent.records if isinstance(r.part, Final)] == [Final("final answer")]
    assert agent.records[-1].part == TurnEnd(Completed())


def test_protocol_empty_stop_is_not_a_reply_then_recovers() -> None:
    """stop + 空正文不算回复：带空回复提醒继续请求，第二次给正文就定稿。"""
    recorder = Recorder()
    script = ScriptModel([Response("\n\n", finish_reason="stop"), Response("the report", finish_reason="stop")])
    agent = Agent(1)
    reason = run_turn(agent, script, text="hi", recorder=recorder)
    assert isinstance(reason, Completed)
    assert script.requests[1].reminder == reminder_empty_reply()
    assert recorder.finals == 1 and recorder.texts == 0
    assert [r.part for r in agent.records if isinstance(r.part, Final)] == [Final("the report")]


def test_protocol_two_empty_stops_end_final_missing() -> None:
    """连续两次 stop + 空正文放弃，收尾 final_missing。"""
    recorder = Recorder()
    empty = Response("", finish_reason="stop")
    script = ScriptModel([empty, empty])
    agent = Agent(1)
    reason = run_turn(agent, script, text="hi", recorder=recorder)
    assert isinstance(reason, FinalMissing)
    assert recorder.finals == 0
    assert agent.records[-1].part == TurnEnd(FinalMissing())


def test_tool_calls_are_executed_then_stop_finalizes() -> None:
    """有工具调用时先执行工具，后续 stop + 可见正文定稿。"""
    recorder = Recorder()
    tool = CounterTool()
    script = ScriptModel([
        Response("calling", tool_calls=(Call("c1", "write", "{}"),)),
        Response("done", finish_reason="stop"),
    ])
    agent = Agent(1)
    reason = run_turn(agent, script, [tool], "hi", recorder)
    assert isinstance(reason, Completed)
    assert tool.called == 1
    assert recorder.finals == 1
    assert agent.records[-2].part == Final("done")


def test_transient_failure_discards_partial_and_retries() -> None:
    """每个瞬断错误都触发一次重试，丢弃失败增量，从已提交历史重发并保留最终阶段。"""
    transient = ["IncompleteStream", "ReadFailed", "ResponseReset", "Timeout", "Truncated", "UpstreamUnavailable"]
    for kind in transient:
        recorder = Recorder()
        script = ScriptModel([
            ModelCallError(kind),  # type: ignore[arg-type]
            Response("clean report", finish_reason="stop"),
        ])
        agent = Agent(1)
        reason = run_turn(agent, script, text="finish", recorder=recorder)
        assert isinstance(reason, Completed), kind
        assert recorder.resets == 1
        assert recorder.finals == 1
        assert agent.records[-2].part == Final("clean report")


def test_transient_exhausted_and_permanent_failures_do_not_retry() -> None:
    """瞬断重试到上限（3 次）；永久失败与取消只尝试一次。"""
    cases = [
        ("IncompleteStream", MAX_TRANSIENT_RETRIES, Failed),
        ("AuthenticationFailed", 1, Failed),
        ("Failed", 1, Failed),
        ("Cancelled", 1, Cancelled),
    ]
    for kind, count, expected in cases:
        script = ScriptModel([ModelCallError(kind)] * 3)  # type: ignore[arg-type]
        agent = Agent(1)
        reason = run_turn(agent, script, text="finish")
        assert script.index == count, kind
        assert isinstance(reason, expected), kind
        if expected is Failed:
            assert reason == Failed(kind)


def test_protocol_goal_open_holds_stop_until_goal_done(tmp_path: Path) -> None:
    """目标开着时 stop + 正文被扣住，提醒先关目标；goal(done) 后再回复才定稿为 Final。"""
    storage, agent = _goal_agent(tmp_path)
    try:
        recorder = Recorder()
        script = ScriptModel([
            Response("", tool_calls=(Call("g1", "goal", '{"action":"set","title":"fix it"}'),)),
            Response("I think I am done", finish_reason="stop"),
            Response("", tool_calls=(Call("g2", "goal", '{"action":"done"}'),)),
            Response("the final report", finish_reason="stop"),
        ])
        reason = run_turn(agent, script, text="fix it", recorder=recorder)
        assert isinstance(reason, Completed)
        assert script.requests[2].reminder == reminder_goal_open()
        # 被扣住的那一段不发 text 也不落 Assistant，只有最后一次回复是 Final。
        assert recorder.texts == 0 and recorder.finals == 1
        assert [r.part for r in agent.records if isinstance(r.part, Final)] == [Final("the final report")]
        assert any(row.text == "target[done] fix it" for row in storage.load_segments(1))
    finally:
        storage.close()


def test_protocol_goal_cancel_allows_final_reply(tmp_path: Path) -> None:
    """目标用 cancel 放弃后，stop + 正文定稿为 Final。"""
    storage, agent = _goal_agent(tmp_path)
    try:
        script = ScriptModel([
            Response("", tool_calls=(Call("g1", "goal", '{"action":"set","title":"fix it"}'),)),
            Response("", tool_calls=(Call("g2", "goal", '{"action":"cancel"}'),)),
            Response("changed my mind", finish_reason="stop"),
        ])
        reason = run_turn(agent, script, text="fix")
        assert isinstance(reason, Completed)
        assert [r.part for r in agent.records if isinstance(r.part, Final)] == [Final("changed my mind")]
    finally:
        storage.close()


def test_protocol_goal_open_hard_after_repeated_stops(tmp_path: Path) -> None:
    """目标开着多次提前 stop 时提醒升级（不终止）——目标开着就一直请求。"""
    storage, agent = _goal_agent(tmp_path)
    try:
        from g2_harness_runtime.reminders import reminder_goal_open_hard

        script = ScriptModel([
            Response("", tool_calls=(Call("g1", "goal", '{"action":"set","title":"fix it"}'),)),
            Response("stop 1", finish_reason="stop"),
            Response("stop 2", finish_reason="stop"),
            Response("stop 3", finish_reason="stop"),
            Response("", tool_calls=(Call("g2", "goal", '{"action":"done"}'),)),
            Response("real report", finish_reason="stop"),
        ])
        reason = run_turn(agent, script, text="fix")
        assert isinstance(reason, Completed)
        assert script.requests[2].reminder == reminder_goal_open()
        assert script.requests[3].reminder == reminder_goal_open_hard()
        assert script.requests[4].reminder == reminder_goal_open_hard()
        assert script.requests[5].reminder is None
        assert [r.part for r in agent.records if isinstance(r.part, Final)] == [Final("real report")]
    finally:
        storage.close()


def test_blank_assistant_text_is_not_recorded() -> None:
    """空白正文不落成 assistant 记录：协议要求 assistant 消息要么有内容、要么有 tool_calls。"""
    script = ScriptModel([Response("\n\n", finish_reason="stop"), Response("ok", finish_reason="stop")])
    agent = Agent(1)
    reason = run_turn(agent, script)
    assert isinstance(reason, Completed)
    # 空白 stop 不发 text、不落 Assistant；只保留最后一次有效回复为 Final。
    assert [type(r.part).__name__ for r in agent.records] == ["Input", "Final", "TurnEnd"]


# ---- 压缩与持久化 ----


def test_dynamic_prompt_reads_state() -> None:
    """Agent 在每次模型请求前按当前状态渲染 prompt。"""
    script = ScriptModel([Response("report", finish_reason="stop")])
    agent = Agent(1)
    agent.prompt = Prompt(render_fn=lambda view: f"sys:{view.last_input()}:{len(view.records)}")
    reason = run_turn(agent, script, text="hi")
    assert isinstance(reason, Completed)
    assert script.requests[0].system == "sys:hi:1"


def test_prompt_render_failure_stops_without_request() -> None:
    """prompt 渲染失败时不发起模型请求，以 Failed(\"RenderFailed\") 收尾。"""

    def failing(_: StateView) -> str:
        raise PromptRenderError("boom")

    script = ScriptModel([Response("unused")])
    agent = Agent(1)
    agent.prompt = Prompt(render_fn=failing)
    reason = run_turn(agent, script, text="hi")
    assert reason == Failed("RenderFailed")
    assert script.requests == []
    assert [type(r.part).__name__ for r in agent.records] == ["Input", "TurnEnd"]
    assert agent.records[-1].part == TurnEnd(Failed("RenderFailed"))


def test_append_assigns_uuid7_and_replace_preserves_it() -> None:
    """每条新记录都带唯一的 UUIDv7；替换记录时保留 uuid。"""
    agent = Agent(1)
    agent.append(1, Input("a"))
    agent.append(1, Assistant("b"))
    uuids = [r.uuid for r in agent.records]
    assert all(u is not None and len(u) == 36 and u[14] == "7" for u in uuids)
    assert len(set(uuids)) == 2
    replaced = _replace_record(agent.records[1], 9)
    assert replaced.uuid == agent.records[1].uuid


def test_run_turn_saves_checkpoint_frame(tmp_path: Path) -> None:
    """run_turn 落盘后保存一帧 checkpoint：view 记录边界、next id 与提示文本。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, "/tmp/checkpoint")
        agent = Agent(1)
        agent.storage = storage
        script = ScriptModel([Response("report", finish_reason="stop")])
        turn = agent.run_turn(script, [], "hi", Observer(), Control(), _env())
        assert isinstance(turn.reason, Completed)
        entry = checkpointing.latest(CheckpointStore(storage), 1)
        assert entry is not None
        view = checkpointing.view_of(entry)
        assert view is not None
        assert view.record_id == 3 and view.record_count == 3
        assert view.next_id == 4 and view.next_turn_id == 2
        assert checkpointing.prompt_of(entry) == default_text()
    finally:
        storage.close()


def test_compaction_saves_compacted_checkpoint(tmp_path: Path) -> None:
    """压缩发生后在 turn 起点保存一帧 compacted 视图，turn 结束再保存一帧。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, "/tmp/compact")
        agent = Agent(1)
        agent.storage = storage
        agent.context_options = agent.context_options.__class__(window_tokens=1200)
        for turn in (1, 2, 3):
            agent.append(turn, Input("x" * 1000))
            agent.append(turn, Assistant("x" * 1000))
            agent.append(turn, TurnEnd(Completed()))
        script = ScriptModel([Response("compacted summary"), Response("done", finish_reason="stop")])
        reason = run_turn(agent, script, text="继续")
        assert isinstance(reason, Completed)
        entries = CheckpointStore(storage).list(Query(config=CheckpointConfig(thread_id="session/1")))
        views = [checkpointing.view_of(entry) for entry in entries]
        assert any(view is not None and view.compacted and view.record_id == 9 for view in views)
    finally:
        storage.close()


def test_compact_runs_before_request_when_over_threshold() -> None:
    """超阈值时先在 turn input 之前写入压缩检查点，再发本轮请求。"""
    agent = Agent(1)
    agent.context_options = agent.context_options.__class__(window_tokens=1200)
    for turn in (1, 2, 3):
        agent.append(turn, Input("x" * 1000))
        agent.append(turn, Assistant("x" * 1000))
        agent.append(turn, TurnEnd(Completed()))
    script = ScriptModel([Response("compacted summary"), Response("done", finish_reason="stop")])
    reason = run_turn(agent, script, text="继续")
    assert isinstance(reason, Completed)
    summary_index = next(i for i, r in enumerate(agent.records) if isinstance(r.part, Summary))
    summary = agent.records[summary_index].part
    assert isinstance(summary, Summary) and summary.until == 3 and summary.text == "compacted summary"
    last_input = max(i for i, r in enumerate(agent.records) if isinstance(r.part, Input))
    assert summary_index < last_input


def test_run_turn_persists_and_restores(tmp_path: Path) -> None:
    """run_turn 把新增记录落盘；restore 后历史一致。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        agent = Agent(1)
        storage.save_cwd(1, "/tmp/p")
        agent.storage = storage
        script = ScriptModel([Response("report", finish_reason="stop")])
        turn = agent.run_turn(script, [], "hi", Observer(), Control(), _env())
        assert isinstance(turn.reason, Completed)
        assert len(turn.added) == 3
        assert agent.state is AgentState.IDLE
        loaded = storage.load_history(1)
        assert [type(r.part).__name__ for r in loaded] == ["Input", "Final", "TurnEnd"]
        restored = Agent.restore(1, loaded)
        assert restored.next_id == 4 and restored.next_turn_id == 2
    finally:
        storage.close()


def test_run_turn_rolls_back_when_append_fails(tmp_path: Path) -> None:
    """append_turn 失败时回滚内存记录并恢复 session 全局序号，之后仍能继续。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, "/tmp/p")
        storage.append_turn(1, [Record(1, None, 1, Input("a")), Record(2, 1, 1, End := TurnEnd(Completed()))])
        storage.append_turn(1, [Record(3, 2, 2, Input("b")), Record(4, 3, 2, End)])
        storage.append_turn(1, [Record(5, 4, 3, Input("old branch"))])
        storage.rewind(1, 4, "test")
        ids = storage.next_ids(1)
        agent = Agent.restore(1, storage.load_history(1))
        agent.next_id = max(agent.next_id, ids.seq)
        agent.next_turn_id = max(agent.next_turn_id, ids.turn)
        assert agent.next_id == 6 and agent.next_turn_id == 4
        agent.storage = storage
        storage.db.execute(
            "CREATE TRIGGER fail_turn4 BEFORE INSERT ON entries WHEN NEW.turn_id = 4 BEGIN SELECT RAISE(ABORT, 'boom'); END"
        )
        script = ScriptModel([Response("report", finish_reason="stop")])
        with pytest.raises(Exception):
            agent.run_turn(script, [], "fail", Observer(), Control(), _env())
        assert agent.next_id == 6 and agent.next_turn_id == 4
        assert len(agent.records) == 4
        storage.db.execute("DROP TRIGGER fail_turn4")
        agent.run_turn(ScriptModel([Response("after", finish_reason="stop")]), [], "after failure", Observer(), Control(), _env())
        loaded = storage.load_history(1)
        assert loaded[4].id == 6 and loaded[4].part == Input("after failure")
    finally:
        storage.close()

def test_blank_assistant_text_is_not_recorded() -> None:
    """空白正文不落成 assistant 记录：协议要求 assistant 消息要么有内容、要么有 tool_calls。

    模型常在有 tool_calls 的响应里带 "\n\n" 正文。旧代码用 `if response.text:`
    判断，于是这些空白落成独立记录，回放时变成既无内容也无 tool_calls 的
    assistant 消息——OpenAI 规范写明 content 只有在带 tool_calls 时才可省。
    """
    script = ScriptModel([Response("\n\n"), Response("\n\n")])
    agent = Agent(1)
    run_turn(agent, script)
    assert [type(r.part).__name__ for r in agent.records] == ["Input", "TurnEnd"]

    # 带 tool_calls 的空白正文同样不落 Assistant（tool_call 自己成记录）。
    # done 缺报告会被拒并纠正，脚本耗尽后以 Failed 收尾；关键是没有空的 Assistant。
    script2 = ScriptModel([Response("\n\n", finish_reason="stop")])
    agent2 = Agent(1)
    run_turn(agent2, script2)
    assert all(type(r.part).__name__ != "Assistant" for r in agent2.records)
