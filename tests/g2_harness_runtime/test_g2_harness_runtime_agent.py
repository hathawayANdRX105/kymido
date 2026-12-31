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
from g2_harness_runtime.reminders import reminder_final_missing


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


class DoneStub:
    """最小 done 工具桩：完成调用（无参数），返回收尾回执。

    真实运行时 done 由 toolset 常驻注入；只测完成协议的用例没有 storage，
    用这个桩保证工具表非空、完成调用能被真正执行。
    """

    name = "done"
    description = "end the turn (stub)"
    risk = Risk.WRITE
    parameters = Parameters()

    def invoke(self, call: Call, env: Env) -> Result:
        """返回收尾文本。"""
        return Result(call.id, "done: stub", False)


def _done_toolset() -> list[Any]:
    """只含 done 桩的工具表（完成协议用例用）。"""
    return [DoneStub()]


def _complete(call_id: str = "complete", arguments: str = "{}") -> Call:
    """完成调用：done 工具（无参数，唯一完成调用）。"""
    return Call(call_id, "done", arguments)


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
    """空正文的 reasoning 响应只落盘 reasoning，不落空 assistant；done 同响应报告收尾 completed。"""
    script = ScriptModel(
        [
            Response("", reasoning="think"),
            Response("report", tool_calls=(_complete(),)),
        ]
    )
    agent = Agent(1)
    reason = run_turn(agent, script)
    assert isinstance(reason, Completed)
    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "Reasoning", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
    assert agent.records[4].part == Final("report")


def test_reasoning_echo_in_content_is_not_resent_as_text() -> None:
    """同响应报告优先：思考回声被抑制后，扣住的候选定稿成 Final 而不重复发 text。"""
    recorder = Recorder()
    script = ScriptModel(
        [Response("thought", reasoning="thought"), Response("", tool_calls=(_complete(),))]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    # flush 拦回声 → HELD 扣住不发 text → promote 定稿成 Final('thought')。
    assert recorder.texts == 0
    assert recorder.reasonings == 1
    assert recorder.finals == 1
    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "Reasoning", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
    assert agent.records[4].part == Final("thought")


def test_reasoning_deltas_are_forwarded_live_and_not_repeated_on_flush() -> None:
    """思考增量送达 sink 时立即转发（界面才能实时播报），收尾 flush 不重发整段。"""

    class StreamingModel:
        def request(self, value: Request) -> ModelResponse:
            assert value.sink is not None
            value.sink(("reasoning", "思"))
            value.sink(("reasoning", "考"))
            return Response("report", reasoning="思考", tool_calls=(_complete(),))

    recorder = Recorder()
    agent = Agent(1)
    reason = run_turn(agent, StreamingModel(), recorder=recorder)  # type: ignore[arg-type]
    assert isinstance(reason, Completed)
    assert [v for k, v in recorder.deltas if k == "reasoning"] == ["思", "考"]


def test_reasoning_echo_candidate_released_as_text_on_failure() -> None:
    """终局失败时扣住的回声候选按文本交付：live 与历史都是同一段正文，不丢内容。"""
    recorder = Recorder()
    script = ScriptModel([Response("thought", reasoning="thought"), ModelCallError("Failed")])
    agent = Agent(1)
    reason = run_turn(agent, script, recorder=recorder)
    assert isinstance(reason, Failed)
    # flush 拦回声；失败路径 release 候选 → live 收到 text('thought')，历史是 Assistant。
    assert recorder.texts == 1
    assert recorder.last_text == "thought"
    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "Reasoning", "Assistant", "TurnEnd"]
    assert agent.records[2].part == Assistant("thought")


def test_reasoning_echo_report_replaces_candidate_silently() -> None:
    """回声候选被更好的报告替换时不补发：同响应报告优先，历史保留草稿。"""
    recorder = Recorder()
    script = ScriptModel(
        [Response("thought", reasoning="thought"), Response("report", tool_calls=(_complete(),))]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.texts == 0
    assert recorder.finals == 1
    finals = [r.part for r in agent.records if isinstance(r.part, Final)]
    assert finals == [Final("report")]


def test_reasoning_echo_suppression_only_fires_within_same_attempt() -> None:
    """抑制只在同一次尝试内生效：第二尝试的同形正文照常落盘并被定稿。"""
    recorder = Recorder()
    script = ScriptModel(
        [Response("thought", reasoning="thought"), Response("thought", tool_calls=(_complete(),))]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    # 第一尝试正文 == 自己的思考被抑制（落 Assistant）；第二尝试有可见正文 → 候选
    # （此刻是第一草稿）被静默替换，同文正文直接走 Final 定稿。
    assert recorder.texts == 0
    assert recorder.finals == 1
    finals = [r.part for r in agent.records if isinstance(r.part, Final)]
    assert finals == [Final("thought")]
    assistants = [r.part for r in agent.records if isinstance(r.part, Assistant)]
    assert assistants == [Assistant("thought")]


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
            Response("done", tool_calls=(_complete(),)),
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
    assert kinds == ["Input", "Assistant", "ToolCallPart", "ToolResultPart", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
    assert agent.records[6].part == Final("done")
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


# ---- 完成协议 ----


def test_protocol_text_held_then_finalized_by_done() -> None:
    """普通文本先扣住不发；complete_task 到达时才以 final 发出一次，记录里只有 final 没有 assistant。"""
    recorder = Recorder()
    script = ScriptModel([Response("final answer"), Response("", tool_calls=(_complete(),))])
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.finals == 1
    assert recorder.texts == 0
    parts = [r.part for r in agent.records]
    assert any(isinstance(p, Final) and p.text == "final answer" for p in parts)
    assert not any(isinstance(p, Assistant) for p in parts)
    assert agent.records[-1].part == TurnEnd(Completed())


def test_protocol_empty_complete_rejected_then_accepted() -> None:
    """无报告的 complete_task 被拒绝并补提示；工具表始终不关闭。"""
    recorder = Recorder()
    empty = Response("", tool_calls=(_complete(),))
    script = ScriptModel([empty, Response("the report", tool_calls=(_complete(),))])
    agent = Agent(1)
    reason = run_turn(agent, script, _done_toolset(), text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert script.reminders == 1
    assert script.closed_requests == 0
    assert recorder.finals == 1
    failed_receipts = [r for r in agent.records if isinstance(r.part, ToolResultPart) and r.part.result.failed]
    assert len(failed_receipts) == 1
    assert failed_receipts[0].part.result.output == reminder_final_missing()


def test_protocol_three_empty_completes_end_final_missing() -> None:
    """连续三次无报告的 complete_task → 纠正耗尽，收尾 final_missing。"""
    empty = Response("", tool_calls=(_complete(),))
    recorder = Recorder()
    script = ScriptModel([empty, empty, empty])
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, FinalMissing)
    assert recorder.finals == 0
    assert agent.records[-1].part == TurnEnd(FinalMissing())


def test_protocol_mixed_batch_rejected_without_side_effects() -> None:
    """complete_task 与普通工具混批被拒绝且普通工具不执行。"""
    recorder = Recorder()
    tool = CounterTool()
    ordinary = Call("ordinary", "write", "{}")
    complete = Response("verified report", tool_calls=(_complete(),))
    script = ScriptModel(
        [
            Response("rejected", tool_calls=(ordinary, _complete("complete"))),
            complete,
        ]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, [tool], "finish", recorder)
    assert isinstance(reason, Completed)
    assert tool.called == 0
    assert recorder.resets == 1
    assert recorder.finals == 1
    assert script.closed_requests == 0


def test_transient_failure_discards_partial_and_retries() -> None:
    """每个瞬断错误都触发一次重试，丢弃失败增量，从已提交历史重发并保留最终阶段。"""
    transient = ["IncompleteStream", "ReadFailed", "ResponseReset", "Timeout", "Truncated", "UpstreamUnavailable"]
    for kind in transient:
        recorder = Recorder()
        script = ScriptModel(
            [
                ModelCallError(kind),  # type: ignore[arg-type]
                Response("clean report", tool_calls=(_complete(),)),
            ]
        )
        agent = Agent(1)
        reason = run_turn(agent, script, _done_toolset(), text="finish", recorder=recorder)
        assert isinstance(reason, Completed), kind
        assert recorder.resets == 1
        assert recorder.finals == 1
        assert script.closed_requests == 0
        assert agent.records[-2].part == Final("clean report")
        assert not any(isinstance(r.part, Assistant) for r in agent.records)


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


def test_protocol_candidate_released_as_text_when_tool_batch_arrives() -> None:
    """候选被普通工具批次作废后补发为文本；只有最终报告是 final。"""
    recorder = Recorder()
    tool = CounterTool()
    ordinary = Call("ordinary", "write", "{}")
    script = ScriptModel(
        [
            Response("draft report"),
            Response("working", tool_calls=(ordinary,)),
            Response("final report", tool_calls=(_complete(),)),
        ]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, [tool], "finish", recorder)
    assert isinstance(reason, Completed)
    assert tool.called == 1
    assert recorder.texts == 2
    assert recorder.finals == 1


def test_protocol_only_last_text_candidate_remains() -> None:
    """连续纯文本只保留最后一个候选，前一个被顶掉时补发为文本。"""
    recorder = Recorder()
    script = ScriptModel([Response("first"), Response("second"), Response("", tool_calls=(_complete(),))])
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.texts == 1
    assert recorder.finals == 1
    finals = [r.part for r in agent.records if isinstance(r.part, Final)]
    assert finals == [Final("second")]


def test_protocol_same_response_report_wins_over_old_candidate() -> None:
    """同响应报告优先：旧候选不再以 text 或 final 发出。"""
    recorder = Recorder()
    script = ScriptModel([Response("old candidate"), Response("new report", tool_calls=(_complete(),))])
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.texts == 0
    assert recorder.finals == 1
    finals = [r.part for r in agent.records if isinstance(r.part, Final)]
    assert finals == [Final("new report")]


def test_protocol_non_empty_complete_arguments_rejected() -> None:
    """完成调用（done）带多余参数被拒绝并补提示，随后合法调用收尾。"""
    recorder = Recorder()
    script = ScriptModel(
        [
            Response("", tool_calls=(_complete("complete", '{"report":"x"}'),)),
            Response("ok", tool_calls=(_complete(),)),
        ]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, _done_toolset(), text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert script.reminders == 1
    assert recorder.finals == 1


def test_protocol_consecutive_texts_exhaust_corrections() -> None:
    """连续纯文本也计入纠正次数，三次后收尾 final_missing。"""
    recorder = Recorder()
    script = ScriptModel([Response("one"), Response("two"), Response("three")])
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, FinalMissing)
    assert recorder.texts == 3
    assert recorder.finals == 0


def test_protocol_candidate_promotion_ignores_whitespace_text() -> None:
    """候选定稿忽略 complete_task 响应的非可见正文；记录顺序为 tool_call/tool_result/final 且序号连续。"""
    recorder = Recorder()
    script = ScriptModel([Response("draft report"), Response("\n", tool_calls=(_complete(),))])
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.finals == 1 and recorder.texts == 0
    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
    assert agent.records[3].part == Final("draft report")
    for index, record in enumerate(agent.records):
        assert record.id == index + 1
        assert record.parent_id == (None if index == 0 else index)


def test_protocol_candidate_promotion_moves_to_end_with_reasoning() -> None:
    """候选定稿移到末尾并保持序号链连续；reasoning 在分类前实时交付，三次都保留。"""
    recorder = Recorder()
    script = ScriptModel(
        [
            Response("draft", reasoning="r1"),
            Response("", reasoning="r2"),
            Response("\n", reasoning="r3", tool_calls=(_complete(),)),
        ]
    )
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Completed)
    assert recorder.finals == 1 and recorder.texts == 0
    assert recorder.reasonings == 3
    kinds = [type(r.part).__name__ for r in agent.records]
    assert kinds == ["Input", "Reasoning", "Reasoning", "Reasoning", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
    assert agent.records[6].part == Final("draft")
    for index, record in enumerate(agent.records):
        assert record.id == index + 1
        assert record.parent_id == (None if index == 0 else index)


def test_protocol_candidate_released_as_text_on_terminal_failure() -> None:
    """候选在终局失败时补发为文本；失败尝试的增量被丢弃。"""
    recorder = Recorder()
    script = ScriptModel([Response("draft report"), ModelCallError("Failed")])
    agent = Agent(1)
    reason = run_turn(agent, script, text="finish", recorder=recorder)
    assert isinstance(reason, Failed)
    assert recorder.texts == 1 and recorder.last_text == "draft report"
    assert recorder.finals == 0
    assert [type(r.part).__name__ for r in agent.records] == ["Input", "Assistant", "TurnEnd"]
    assert agent.records[1].part == Assistant("draft report")


# ---- 压缩与持久化 ----


def test_dynamic_prompt_reads_state() -> None:
    """Agent 在每次模型请求前按当前状态渲染 prompt。"""
    script = ScriptModel([Response("report", tool_calls=(_complete(),))])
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
        script = ScriptModel([Response("report", tool_calls=(_complete(),))])
        turn = agent.run_turn(script, [], "hi", Observer(), Control(), _env())
        assert isinstance(turn.reason, Completed)
        entry = checkpointing.latest(CheckpointStore(storage), 1)
        assert entry is not None
        view = checkpointing.view_of(entry)
        assert view is not None
        assert view.record_id == 5 and view.record_count == 5
        assert view.next_id == 6 and view.next_turn_id == 2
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
        script = ScriptModel([Response("compacted summary"), Response("done", tool_calls=(_complete(),))])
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
    script = ScriptModel([Response("compacted summary"), Response("done", tool_calls=(_complete(),))])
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
        script = ScriptModel([Response("report", tool_calls=(_complete(),))])
        turn = agent.run_turn(script, [], "hi", Observer(), Control(), _env())
        assert isinstance(turn.reason, Completed)
        assert len(turn.added) == 5
        assert agent.state is AgentState.IDLE
        loaded = storage.load_history(1)
        assert [type(r.part).__name__ for r in loaded] == ["Input", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
        restored = Agent.restore(1, loaded)
        assert restored.next_id == 6 and restored.next_turn_id == 2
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
        script = ScriptModel([Response("report", tool_calls=(_complete(),))])
        with pytest.raises(Exception):
            agent.run_turn(script, [], "fail", Observer(), Control(), _env())
        assert agent.next_id == 6 and agent.next_turn_id == 4
        assert len(agent.records) == 4
        storage.db.execute("DROP TRIGGER fail_turn4")
        agent.run_turn(ScriptModel([Response("after", tool_calls=(_complete(),))]), [], "after failure", Observer(), Control(), _env())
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
    script2 = ScriptModel([Response("\n\n", tool_calls=(_complete(),))])
    agent2 = Agent(1)
    run_turn(agent2, script2)
    assert all(type(r.part).__name__ != "Assistant" for r in agent2.records)
