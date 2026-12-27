"""Agent loop：会话记录历史 + 驱动它的状态机循环。

完成语义与纯规则在 `completion.py`，工具调度在 `tool_dispatch.py`。
- 上游瞬断（不完整流/读失败/超时/截断）有界重试 3 次并广播 response_reset；
  失败/被拒响应从不落盘、从不派发工具。
- 纠正通过下一请求的 system 提醒传达，不伪造用户消息或改写历史。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from g0_core.harness_types.context_options import Options
from g0_core.harness_types.model_contract import (
    Model,
    ModelCallError,
    Request,
    Response,
)
from g0_core.harness_types.record import (
    ActiveTurn,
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
    Part,
    Reasoning,
    Record,
    SessionMeta,
    Snapshot,
    StopReason,
    ToolCallPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Env, Tool
from g1_harness_context import compact_if_needed, estimate_tokens
from g1_harness_storage.checkpoint.id import uuid7
from g1_harness_storage.checkpoint.store import Store as CheckpointStore
from g1_harness_storage.checkpoint.types import Origin
from g1_prompt import Prompt
from g1_state import View as StateView

from . import checkpointing
from .checkpointing import Frame as CheckpointFrame
from .completion import (
    COMPLETE_ACCEPTED,
    COMPLETE_TASK_NAME,
    MAX_PROTOCOL_CORRECTIONS,
    MAX_TRANSIENT_RETRIES,
    REMINDER_BATCH_REJECTED,
    REMINDER_EMPTY_ARGUMENTS,
    REMINDER_FINAL_MISSING,
    ResponseVerdict,
    first_completion_call,
    has_visible_text,
    is_complete_arguments,
    prepare_tools,
)
from .tool_dispatch import dispatch_tool_call, record_tool_result

_LOGGER = logging.getLogger(__name__)


class AgentError(Exception):
    """Agent 级错误：Busy / NotRegistered / InvalidCandidate。"""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class _Transition(Enum):
    """状态机转移事件。"""

    PREPARED = "prepared"
    MODEL_RESPONSE = "model_response"
    RETRY = "retry"
    TOOL_RESULT = "tool_result"
    CANCEL_REQUESTED = "cancel_requested"
    TURN_STOPPED = "turn_stopped"


@dataclass(slots=True)
class _TurnCtx:
    """run 循环的临时量；状态在 Agent 上。"""

    turn_id: int
    started_at: int
    start_len: int
    terminal: StopReason | None = None
    has_input: bool = False
    candidate: int | None = None
    sent_tools: tuple[Tool, ...] = ()
    reminder: str | None = None
    corrections: int = 0
    retries: int = 0
    attempt: int = 0
    response: Response | None = None


@dataclass(slots=True)
class _AttemptSink:
    """把模型增量先攒起来：分类决定终局后，正文按 text 或 final 一次性发出。

    思考没有分类问题，增量到达时就实时转发给界面（仍留缓冲做回声判定）。
    """

    sink: Any
    text_buf: list[str] = field(default_factory=list)
    reasoning_buf: list[str] = field(default_factory=list)
    reasoning_emitted: str | None = None

    def on_delta(self, delta: tuple[str, Any]) -> None:
        """接收模型增量：思考实时转发，正文缓冲等分类结果。"""
        kind, value = delta
        if kind == "text":
            self.text_buf.append(value)
        elif kind == "reasoning":
            self.reasoning_buf.append(value)
            if self.sink is not None:
                self.sink(("reasoning", value))

    def flush(self) -> None:
        """把缓冲的正文作为 text 增量发出。

        部分上游（实测 glm 系经网关）会把同一段思考同时放进 reasoning_content
        和 content 两路：正文 == 已发思考时它是思考的回声，不重复作为正文发出，
        否则聊天里同一段文字出现 🧠 与 💬 两行。
        """
        if self.sink is None or not self.text_buf:
            return
        text = "".join(self.text_buf)
        if self.reasoning_emitted is not None and text == self.reasoning_emitted:
            return
        self.sink(("text", text))

    def flush_reasoning(self, response: Response) -> None:
        """收尾思考：增量已实时转发过的不再重发；没有增量（只有 response.reasoning）时补发整段。"""
        streamed = bool(self.reasoning_buf)
        text = "".join(self.reasoning_buf) or (response.reasoning or "")
        if not text:
            return
        if self.sink is not None and not streamed:
            self.sink(("reasoning", text))
        self.reasoning_buf.clear()
        self.reasoning_emitted = text

    def finish(self, response: Response) -> None:
        """没有缓冲正文时把响应正文补发为 text 增量；与已发思考相同的正文视为回声，不补发。"""
        if (
            not self.text_buf
            and response.text
            and self.sink is not None
            and response.text != self.reasoning_emitted
        ):
            self.sink(("text", response.text))

    def flush_final(self, response: Response) -> None:
        """把有效最终报告作为 final 增量发出（优先用缓冲正文）。"""
        if self.sink is None:
            return
        buffered = "".join(self.text_buf)
        if has_visible_text(buffered):
            self.sink(("final", buffered))
        elif has_visible_text(response.text):
            self.sink(("final", response.text))


@dataclass(slots=True)
class Turn:
    """一个 turn 的结果：终态原因与本 turn 新增的记录。"""

    reason: StopReason
    added: list[Record]


def _now_ms() -> int:
    return int(time.time() * 1000)


def _model_failure_text(exc: ModelCallError) -> str:
    """模型调用失败的文字：细节与 kind 不同时保留细节，便于界面显示上游错误。"""
    detail = str(exc)
    if detail and detail != exc.kind:
        return f"{exc.kind}: {detail}"
    return exc.kind


def _next_seq(current: int, seen: int) -> int:
    return max(current, seen + 1)


def _replace_record(record: Record, new_id: int, *, parent_id: int | None = None, part: Part | None = None) -> Record:
    """Record 是不可变的；定稿/重排时整体替换（parent 链先置空，稍后统一重排）。"""

    return Record(
        id=new_id,
        parent_id=record.parent_id if parent_id is None and new_id == record.id else parent_id,
        turn_id=record.turn_id,
        part=part if part is not None else record.part,
        uuid=record.uuid,
        created_at=record.created_at,
    )


class Agent:
    """会话记录历史 + 驱动它的状态机循环。"""

    def __init__(self, agent_id: int) -> None:
        self.id = agent_id
        self.records: list[Record] = []
        self.next_id = 1
        self.next_turn_id = 1
        self.context_options: Options = Options()
        self.cwd: str | None = None
        self.meta = SessionMeta()
        self.state = AgentState.IDLE
        self.last_outcome: StopReason | None = None
        self.active_turn: ActiveTurn | None = None
        self.storage: Any = None  # g1_harness_storage.Storage
        # 系统提示来源；默认静态文本，应用层可注入动态渲染。
        self.prompt: Prompt = Prompt()

    # ---- 恢复与元数据 ----
    @classmethod
    def restore(cls, agent_id: int, records: list[Record]) -> Agent:
        """从已保存的历史记录重建 Agent 并恢复序号。"""
        agent = cls(agent_id)
        agent.records = list(records)
        for record in records:
            agent.next_id = _next_seq(agent.next_id, record.id)
            agent.next_turn_id = _next_seq(agent.next_turn_id, record.turn_id)
        return agent

    def set_cwd(self, cwd: str) -> None:
        """设置会话工作目录。"""
        self.cwd = cwd

    def set_title(self, title: str) -> None:
        """设置会话标题；空标题表示清除。"""
        self.meta.title = None if title == "" else title

    def set_archived(self, archived: bool) -> None:
        """设置归档标记并同步 Agent 状态。"""
        self.meta.archived = archived
        if archived:
            self.state = AgentState.ARCHIVED
        elif self.state is AgentState.ARCHIVED:
            self.state = AgentState.IDLE

    # ---- turn 生命周期 ----
    def begin_turn(self) -> int:
        """开始新 turn（仅 IDLE 允许），返回 turn 号。"""
        if self.state is not AgentState.IDLE:
            raise AgentError("Busy")
        turn_id = self.next_turn_id
        self.next_turn_id += 1
        self.active_turn = ActiveTurn(turn_id)
        self.state = AgentState.PREPARING
        return turn_id

    def finish_turn(self, reason: StopReason) -> None:
        """以给定终态结束 turn 并回到 IDLE。"""
        self.last_outcome = reason
        self.active_turn = None
        self.state = AgentState.IDLE

    def fail_persist(self, reason: StopReason) -> None:
        """持久化失败时以给定终态收尾并回到 IDLE。"""
        self.last_outcome = reason
        self.active_turn = None
        self.state = AgentState.IDLE

    def cancel(self) -> bool:
        """给当前 turn 置取消位；没有活动 turn 返回 False。"""
        if self.active_turn is not None:
            self.active_turn.cancel = True
            return True
        return False

    def turn_cancelled(self) -> bool:
        """当前 turn 是否已被取消。"""
        return self.active_turn is not None and self.active_turn.cancel

    def abort_turn(self, reason: StopReason) -> None:
        """强制回到 idle，仅用于准入反转。"""
        self.last_outcome = reason
        self.active_turn = None
        self.state = AgentState.IDLE

    def acknowledge(self) -> None:
        """清除已读的终态。"""
        self.last_outcome = None

    def snapshot(self) -> Snapshot:
        """当前状态快照。"""
        return Snapshot(self.state, self.last_outcome, self.meta.archived)

    # ---- 记录 ----
    def append(self, turn_id: int, part: Part) -> None:
        """追加一条记录并生成 UUIDv7。"""
        parent_id = self.records[-1].id if self.records else None
        self.records.append(
            Record(id=self.next_id, parent_id=parent_id, turn_id=turn_id, part=part, uuid=uuid7())
        )
        self.next_id += 1

    def rollback_to(self, length: int) -> None:
        """回滚到给定长度并重算 next_id / next_turn_id。"""
        del self.records[length:]
        self.next_id = 1
        self.next_turn_id = 1
        for record in self.records:
            self.next_id = _next_seq(self.next_id, record.id)
            self.next_turn_id = _next_seq(self.next_turn_id, record.turn_id)

    # ---- 主循环 ----
    def run(
        self,
        model: Model,
        tools: Sequence[Tool],
        input_text: str,
        observer: Observer,
        control: Control,
        env: Env,
    ) -> StopReason:
        """驱动状态机跑一个 turn，返回终态原因。"""
        if self.state is AgentState.PREPARING and self.active_turn is not None:
            turn_id = self.active_turn.id
        else:
            try:
                turn_id = self.begin_turn()
            except AgentError as exc:
                return Failed(exc.kind)

        ctx = _TurnCtx(turn_id=turn_id, started_at=_now_ms(), start_len=len(self.records))

        while True:
            happened: _Transition
            if self.state is AgentState.PREPARING:
                happened = self._preparing(ctx, model, input_text, control, tools)
            elif self.state is AgentState.MODELING:
                happened = self._modeling(ctx, model, observer, control)
            elif self.state is AgentState.TOOLING:
                happened = self._tooling(ctx, tools, observer, env, control)
            elif self.state is AgentState.CANCELLING:
                happened = _Transition.TURN_STOPPED
            elif self.state is AgentState.PERSISTING:
                terminal = ctx.terminal if ctx.terminal is not None else Failed("missing terminal reason")
                if ctx.has_input:
                    self.append(turn_id, TurnEnd(terminal))
                    self.records[-1] = Record(
                        id=self.records[-1].id,
                        parent_id=self.records[-1].parent_id,
                        turn_id=turn_id,
                        part=TurnEnd(terminal),
                        created_at=_now_ms(),
                    )
                return terminal
            else:  # IDLE / ARCHIVED
                return ctx.terminal if ctx.terminal is not None else Failed("invalid agent state")

            # 转移矩阵
            if self.state is AgentState.PREPARING:
                if happened is _Transition.PREPARED:
                    self.state = AgentState.MODELING
                elif happened is _Transition.CANCEL_REQUESTED:
                    self.state = AgentState.CANCELLING
                else:
                    self.state = AgentState.PERSISTING
            elif self.state is AgentState.MODELING:
                if happened is _Transition.MODEL_RESPONSE:
                    has_calls = bool(ctx.response is not None and ctx.response.tool_calls)
                    self.state = AgentState.TOOLING if has_calls else AgentState.PERSISTING
                elif happened is _Transition.RETRY:
                    pass
                elif happened is _Transition.CANCEL_REQUESTED:
                    self.state = AgentState.CANCELLING
                else:
                    self.state = AgentState.PERSISTING
            elif self.state is AgentState.TOOLING:
                if happened is _Transition.TOOL_RESULT:
                    self.state = AgentState.MODELING
                elif happened is _Transition.CANCEL_REQUESTED:
                    self.state = AgentState.CANCELLING
                else:
                    self.state = AgentState.PERSISTING
            elif self.state is AgentState.CANCELLING:
                self.state = AgentState.PERSISTING

    # ---- 各状态的工作 ----
    def _preparing(
        self,
        ctx: _TurnCtx,
        model: Model,
        input_text: str,
        control: Control,
        tools: Sequence[Tool],
    ) -> _Transition:
        if control.cancelled() or self.turn_cancelled():
            self.rollback_to(ctx.start_len)
            ctx.terminal = Cancelled()
            return _Transition.CANCEL_REQUESTED

        compacted = False
        try:
            compacted = compact_if_needed(
                model,
                self.records,
                ctx.turn_id,
                estimate_tokens(input_text),
                self.context_options,
                control,
                self.append,
            )
        except ModelCallError as exc:
            if exc.kind == "Cancelled":
                self.rollback_to(ctx.start_len)
                ctx.terminal = Cancelled()
                return _Transition.CANCEL_REQUESTED
        except Exception:  # noqa: BLE001 - 压缩失败不阻塞对话
            pass

        # 压缩帧：本 turn 的摘要还没落盘，记录边界停在 turn 起点，
        # 作为压缩前状态的恢复点；turn 结束还会再落一帧。
        if compacted:
            boundary = self.records[ctx.start_len - 1].id if ctx.start_len > 0 else 0
            self._save_checkpoint(
                CheckpointFrame(origin=Origin.UPDATE, turn_id=ctx.turn_id, record_id=boundary, compacted=True)
            )

        self.append(ctx.turn_id, Input(input_text))
        last = self.records[-1]
        self.records[-1] = Record(last.id, last.parent_id, last.turn_id, last.part, created_at=ctx.started_at)
        ctx.has_input = True

        ctx.sent_tools = prepare_tools(tools)
        return _Transition.PREPARED

    def _state_view(self, turn_id: int) -> StateView:
        """当前 turn 的只读状态投影，供 prompt 渲染使用。"""
        return StateView(session_id=self.id, turn_id=turn_id, cwd=self.cwd or "", records=self.records, meta=self.meta)

    def _save_checkpoint(self, frame: CheckpointFrame) -> None:
        """落一帧 checkpoint：状态投影 + 当前提示；失败只记录，不影响 turn。"""
        if self.storage is None:
            return
        try:
            resolved = CheckpointFrame(
                origin=frame.origin,
                turn_id=frame.turn_id,
                record_id=frame.record_id,
                prompt=self.prompt.render(self._state_view(frame.turn_id)),
                compacted=frame.compacted,
                archived=frame.archived,
            )
            checkpointing.save_agent(CheckpointStore(self.storage), self, resolved)
        except Exception as exc:  # noqa: BLE001 - checkpoint 失败不影响 turn
            _LOGGER.warning("checkpoint save failed: %s", exc)

    def _modeling(
        self,
        ctx: _TurnCtx,
        model: Model,
        observer: Observer,
        control: Control,
    ) -> _Transition:
        try:
            return self._modeling_inner(ctx, model, observer, control)
        finally:
            # 任何终局路径（取消、失败、纠正耗尽）都要把扣住的候选作为普通文本交付；
            # 正常完成时候选已在 classify 里定稿或作废，这里为空操作。
            if ctx.terminal is not None:
                self._release_candidate(ctx, observer)

    def _modeling_inner(
        self,
        ctx: _TurnCtx,
        model: Model,
        observer: Observer,
        control: Control,
    ) -> _Transition:
        if control.cancelled() or self.turn_cancelled():
            ctx.terminal = Cancelled()
            self._emit_reset(observer, ctx.attempt)
            return _Transition.CANCEL_REQUESTED

        try:
            system_prompt = self.prompt.render(self._state_view(ctx.turn_id))
        except Exception:  # noqa: BLE001 - prompt 渲染失败不发起请求
            ctx.terminal = Failed("RenderFailed")
            return _Transition.TURN_STOPPED

        ctx.attempt += 1
        if observer.on_delta is not None:
            observer.on_delta(("attempt_start", ctx.attempt))
        proxy = _AttemptSink(observer.on_delta)
        request = Request(
            history=list(self.records),
            system=system_prompt,
            tools=ctx.sent_tools,
            reminder=ctx.reminder,
            sink=proxy.on_delta if observer.on_delta is not None else None,
            context_options=self.context_options,
            request_config=control.model_config,
        )
        try:
            response = model.request(request)
        except ModelCallError as exc:
            self._emit_reset(observer, ctx.attempt)
            if exc.kind == "Cancelled" or control.cancelled() or self.turn_cancelled():
                ctx.terminal = Cancelled()
                return _Transition.CANCEL_REQUESTED
            if exc.is_transient():
                ctx.retries += 1
                if ctx.retries < MAX_TRANSIENT_RETRIES:
                    return _Transition.RETRY
            ctx.terminal = Failed(_model_failure_text(exc))
            return _Transition.TURN_STOPPED

        ctx.response = response
        if control.cancelled() or self.turn_cancelled():
            self._emit_reset(observer, ctx.attempt)
            ctx.terminal = Cancelled()
            return _Transition.CANCEL_REQUESTED
        ctx.retries = 0
        proxy.flush_reasoning(response)
        outcome = self._classify(ctx, observer)

        match outcome:
            case ResponseVerdict.REJECTED:
                self._emit_reset(observer, ctx.attempt)
            case ResponseVerdict.HELD:
                pass  # 正文被扣住，等 complete_task 定稿
            case ResponseVerdict.ACCEPTED if ctx.terminal is not None:
                proxy.flush_final(response)  # 终止响应只交付最终报告
            case ResponseVerdict.ACCEPTED:
                proxy.flush()
                proxy.finish(response)
            case _:
                proxy.flush()
                proxy.finish(response)

        if ctx.terminal is not None:
            ctx.response = None
            return _Transition.TURN_STOPPED
        if outcome is not ResponseVerdict.ACCEPTED:
            ctx.response = None
            return _Transition.RETRY
        return _Transition.MODEL_RESPONSE

    def _tooling(
        self,
        ctx: _TurnCtx,
        tools: Sequence[Tool],
        observer: Observer,
        env: Env,
        control: Control,
    ) -> _Transition:
        calls = ctx.response.tool_calls if ctx.response is not None else ()
        for call in calls:
            if control.cancelled() or self.turn_cancelled():
                ctx.terminal = Cancelled()
                return _Transition.CANCEL_REQUESTED
            dispatch_tool_call(tools, ctx.turn_id, call, observer, env, self.append)
        ctx.response = None
        return _Transition.TOOL_RESULT

    # ---- 完成分类、纠正与重试 ----
    def _classify(self, ctx: _TurnCtx, observer: Observer) -> ResponseVerdict:
        assert ctx.response is not None
        response = ctx.response
        completion = first_completion_call(response.tool_calls)

        if completion is not None:
            if len(response.tool_calls) != 1:
                return self._reject_batch(ctx, observer, REMINDER_BATCH_REJECTED)
            if not is_complete_arguments(response.tool_calls[completion].arguments):
                return self._reject_batch(ctx, observer, REMINDER_EMPTY_ARGUMENTS)
            if has_visible_text(response.text) and not self._prefer_candidate(ctx, response.text):
                ctx.candidate = None
                self._commit(ctx, observer, final=True)
                ctx.terminal = Completed()
                return ResponseVerdict.ACCEPTED
            if ctx.candidate is not None:
                # 候选正文（上一轮的完整报告）定稿；本轮同响应的过渡语不再重复落 Final。
                self._commit(ctx, observer, final=True, include_text=False)
                self._promote_candidate(ctx, observer)
                ctx.terminal = Completed()
                return ResponseVerdict.ACCEPTED
            return self._reject_batch(ctx, observer, REMINDER_FINAL_MISSING)

        if not response.tool_calls:
            if not has_visible_text(response.text):
                self._commit(ctx, observer, final=False)
                self._correct(ctx, REMINDER_FINAL_MISSING)
                return ResponseVerdict.CORRECTED
            self._release_candidate(ctx, observer)
            self._commit(ctx, observer, final=False)
            self._hold_candidate(ctx)
            self._correct(ctx, REMINDER_FINAL_MISSING)
            return ResponseVerdict.HELD

        self._release_candidate(ctx, observer)
        self._commit(ctx, observer, final=False)
        ctx.corrections = 0
        ctx.reminder = None
        return ResponseVerdict.ACCEPTED

    def _hold_candidate(self, ctx: _TurnCtx) -> None:
        ctx.candidate = self.records[-1].id

    def _prefer_candidate(self, ctx: _TurnCtx, text: str) -> bool:
        """complete_task 同响应正文短得像过渡语时，让已扣住的候选正文定稿。

        模型先写了完整报告（纯文本，被扣成候选），下一轮回一句“好的，现在
        调用 complete_task”并带工具调用——那句话不该盖掉真正的报告。
        """
        if ctx.candidate is None:
            return False
        candidate = self._candidate_text(ctx.candidate)
        if candidate is None or not candidate.strip():
            return False
        return len(text.strip()) * 2 < len(candidate.strip())

    def _candidate_text(self, candidate: int) -> str | None:
        for record in self.records:
            if record.id != candidate:
                continue
            part = record.part
            if isinstance(part, Assistant):
                return part.text
            if isinstance(part, Final):
                return part.text
            return None
        return None

    def _release_candidate(self, ctx: _TurnCtx, observer: Observer) -> None:
        if ctx.candidate is None:
            return
        candidate = ctx.candidate
        ctx.candidate = None
        text = self._candidate_text(candidate)
        if text and observer.on_delta is not None:
            observer.on_delta(("text", text))

    def _promote_candidate(self, ctx: _TurnCtx, observer: Observer) -> None:
        candidate = ctx.candidate
        if candidate is None:
            raise AgentError("InvalidCandidate")
        ctx.candidate = None
        at = next((i for i, r in enumerate(self.records) if r.id == candidate), None)
        if at is None:
            raise AgentError("InvalidCandidate")
        part = self.records[at].part
        if not isinstance(part, Assistant):
            raise AgentError("InvalidCandidate")
        text = part.text
        moved = self.records.pop(at)
        # 候选之后的记录整体前移一格，再把定稿报告放到末尾；最后重排序号为 1..n。
        tail = self.records[at:]
        new_ids: list[int] = []
        for record in tail:
            new_ids.append(candidate)
            candidate += 1
        self.records[at:] = [_replace_record(record, new_id) for record, new_id in zip(tail, new_ids, strict=True)]
        self.records.append(_replace_record(moved, self.next_id - 1, part=Final(text)))
        for index, record in enumerate(self.records):
            parent = None if index == 0 else self.records[index - 1].id
            self.records[index] = _replace_record(record, record.id, parent_id=parent)
        if observer.on_delta is not None:
            observer.on_delta(("final", text))

    def _correct(self, ctx: _TurnCtx, reminder: str) -> None:
        ctx.corrections += 1
        ctx.reminder = reminder
        if ctx.corrections >= MAX_PROTOCOL_CORRECTIONS:
            ctx.terminal = FinalMissing()

    def _reject_batch(self, ctx: _TurnCtx, observer: Observer, reminder: str) -> ResponseVerdict:
        assert ctx.response is not None
        for call in ctx.response.tool_calls:
            self.append(ctx.turn_id, ToolCallPart(call))
        for call in ctx.response.tool_calls:
            if observer.on_tool is not None:
                observer.on_tool(("call", call))
            record_tool_result(self.append, ctx.turn_id, observer, call.id, reminder, True)
        self._correct(ctx, reminder)
        return ResponseVerdict.REJECTED

    def _commit(self, ctx: _TurnCtx, observer: Observer, *, final: bool, include_text: bool = True) -> None:
        assert ctx.response is not None
        start = len(self.records)
        try:
            response = ctx.response
            if response.reasoning:
                self.append(ctx.turn_id, Reasoning(response.reasoning))
            if final:
                for call in response.tool_calls:
                    self.append(ctx.turn_id, ToolCallPart(call))
                    if call.name == COMPLETE_TASK_NAME:
                        if observer.on_tool is not None:
                            observer.on_tool(("call", call))
                        record_tool_result(self.append, ctx.turn_id, observer, call.id, COMPLETE_ACCEPTED, False)
                if include_text and has_visible_text(response.text):
                    self.append(ctx.turn_id, Final(response.text))
                return
            if response.text:
                self.append(ctx.turn_id, Assistant(response.text))
            for call in response.tool_calls:
                self.append(ctx.turn_id, ToolCallPart(call))
        except BaseException:
            self.rollback_to(start)
            raise

    @staticmethod
    def _emit_reset(observer: Observer, attempt: int) -> None:
        if observer.on_delta is not None:
            observer.on_delta(("attempt_reset", attempt))

    # ---- 持久化的 turn 入口 ----
    def run_turn(
        self,
        model: Model,
        tools: Sequence[Tool],
        input_text: str,
        observer: Observer,
        control: Control,
        env: Env,
    ) -> Turn:
        """跑一个 turn 并把新增记录落盘；持久化失败时回滚内存记录并抛出。"""
        if self.state is not AgentState.IDLE and not (self.state is AgentState.PREPARING and self.active_turn is not None):
            raise AgentError("Busy")
        if self.storage is None:
            raise AgentError("NotRegistered")

        if control.model_config is not None and control.model_config.context_window is not None:
            self.context_options.window_tokens = control.model_config.context_window
        history_start = len(self.records)
        next_id_before = self.next_id
        next_turn_before = self.next_turn_id

        reason = self.run(model, tools, input_text, observer, control, env)

        if len(self.records) > history_start:
            try:
                self.storage.append_turn(self.id, self.records[history_start:])
            except Exception as exc:  # noqa: BLE001 - 持久化失败：回滚并恢复全局序号
                self.rollback_to(history_start)
                self.next_id = next_id_before
                self.next_turn_id = next_turn_before
                self.fail_persist(Failed(exc.__class__.__name__))
                raise
            # turn 已原子落盘，记录边界就是最后一条记录；这一帧是恢复锚点。
            turn_id = self.active_turn.id if self.active_turn is not None else 0
            self._save_checkpoint(CheckpointFrame(origin=Origin.STEP, turn_id=turn_id))
        self.finish_turn(reason)
        return Turn(reason, self.records[history_start:])
