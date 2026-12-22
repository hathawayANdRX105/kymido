"""Agent：会话记录历史 + 驱动它的状态机循环。

完成语义：
- `complete_task` 是每个 turn 注入的唯一完成控制工具：最终报告放在同响应正文，
  或写在更早的纯文本响应里由 `complete_task` 定稿；turn 收尾为 completed。
- 连续协议纠正上限 3 次：漏调完成、混批、参数非法、纯文本未走终止协议、
  缺最终报告，达到上限收尾为 final_missing。
- 上游瞬断（不完整流/读失败/超时/截断）有界重试 3 次并广播 response_reset；
  失败/被拒响应从不落盘、从不派发工具。
- 纠正通过下一请求的 system 提醒传达，不伪造用户消息或改写历史。
"""

from __future__ import annotations

import json
import threading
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
    RequestConfig,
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
    MaxIters,
    Observer,
    Part,
    Reasoning,
    Record,
    SessionMeta,
    Snapshot,
    StopReason,
    Summary,
    ToolCallPart,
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
    Tool,
)
from g1_harness_context import compact_if_needed, estimate_tokens

SYSTEM_PROMPT = (
    "You are a helpful coding agent. The turn ends only when you call complete_task, exactly once. "
    "Put the final report in the text of that same response and call no other tool there. "
    "If you already wrote the final report in a previous message, call complete_task with no extra text."
)

COMPLETE_TASK_NAME = "complete_task"
COMPLETE_TASK_DESCRIPTION = (
    "Terminate the turn. Call this exactly once, when the task is\n"
    "finished. Write the final report in the same response's text, or\n"
    "call it with no extra text when the report was already written.\n"
    "No further model request follows this call."
)
_COMPLETE_TASK_PARAMETERS = Parameters()

MAX_PROTOCOL_CORRECTIONS = 3
MAX_TRANSIENT_RETRIES = 3

REMINDER_FINAL_MISSING = (
    "[system] The final report is missing. Write the report and call complete_task in the same response, "
    "or call complete_task now if you already wrote it."
)
REMINDER_BATCH_REJECTED = (
    "[system] complete_task must be the only tool call in its response. "
    "The mixed batch was rejected with no side effects. Call complete_task alone when the task is fully done."
)
REMINDER_EMPTY_ARGUMENTS = (
    "complete_task arguments must be an empty JSON object or omitted. Call complete_task alone with no parameters."
)
COMPLETE_ACCEPTED = "complete_task accepted: the final report was received and the turn is complete."


class AgentError(Exception):
    """Agent 级错误：Busy / NotRegistered / InvalidCandidate。"""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class _Event(Enum):
    """状态机转移事件。"""

    PREPARED = "prepared"
    MODEL_RESPONSE = "model_response"
    RETRY = "retry"
    TOOL_RESULT = "tool_result"
    CANCEL_REQUESTED = "cancel_requested"
    TURN_STOPPED = "turn_stopped"


class _Outcome(Enum):
    """一次模型响应的分类结果。"""

    ACCEPTED = "accepted"
    CORRECTED = "corrected"
    REJECTED = "rejected"
    HELD = "held"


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
    """把模型增量先攒起来：分类决定终局后，正文按 text 或 final 一次性发出。"""

    sink: Any
    text_buf: list[str] = field(default_factory=list)
    reasoning_buf: list[str] = field(default_factory=list)

    def on_delta(self, delta: tuple[str, Any]) -> None:
        kind, value = delta
        if kind == "text":
            self.text_buf.append(value)
        elif kind == "reasoning":
            self.reasoning_buf.append(value)

    def flush(self) -> None:
        if self.sink is not None and self.text_buf:
            self.sink(("text", "".join(self.text_buf)))

    def flush_reasoning(self, response: Response) -> None:
        text = "".join(self.reasoning_buf) or (response.reasoning or "")
        if not text:
            return
        if self.sink is not None:
            self.sink(("reasoning", text))
        self.reasoning_buf.clear()

    def finish(self, response: Response) -> None:
        if not self.text_buf and response.text and self.sink is not None:
            self.sink(("text", response.text))

    def flush_final(self, response: Response) -> None:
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


def _next_seq(current: int, seen: int) -> int:
    return max(current, seen + 1)


def _replace_record(record: Record, new_id: int, *, parent_id: int | None = None, part: Part | None = None) -> Record:
    """Record 是不可变的；定稿/重排时整体替换（parent 链先置空，稍后统一重排）。"""

    return Record(
        id=new_id,
        parent_id=record.parent_id if parent_id is None and new_id == record.id else parent_id,
        turn_id=record.turn_id,
        part=part if part is not None else record.part,
        created_at=record.created_at,
    )


def has_visible_text(text: str) -> bool:
    """报告至少要有可读字符；只有标点或空白（例如占位符 "..."）不算有效最终报告。"""
    for ch in text:
        if ch.isalnum() or ord(ch) >= 0x80:
            return True
    return False


def prepare_tools(tools: Sequence[Tool]) -> tuple[Tool, ...]:
    """应用工具保持原序；同名项由固定控制定义取代，恰好注入一次。"""

    class _CompleteTask:
        name = COMPLETE_TASK_NAME
        description = COMPLETE_TASK_DESCRIPTION
        risk = Risk.READ
        parameters = _COMPLETE_TASK_PARAMETERS

        def invoke(self, call: Call, env: Env) -> Result:
            return Result(call.id, "", False)

    filtered = [tool for tool in tools if tool.name != COMPLETE_TASK_NAME]
    filtered.append(_CompleteTask())
    return tuple(filtered)


def first_completion_call(calls: Sequence[Call]) -> int | None:
    """响应里第一个 complete_task 调用的下标；没有返回 None。"""
    for index, call in enumerate(calls):
        if call.name == COMPLETE_TASK_NAME:
            return index
    return None


def is_complete_arguments(arguments: str) -> bool:
    """完成调用的参数校验：空或省略视为合法，否则必须是空 JSON 对象。"""
    if not arguments.strip():
        return True
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return False
    match parsed:
        case dict() as obj:
            return not obj
        case _:
            return False


def validate_arguments(tool: Tool, arguments: str) -> str | None:
    """按工具 schema 校验必需字段的缺失与类型；合法返回 None，否则返回错误说明。"""
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return "invalid arguments: not valid JSON"
    match parsed:
        case dict() as parsed_obj:
            pass
        case _:
            return "invalid arguments: must be a JSON object"
    properties = {prop.name: prop for prop in tool.parameters.properties}
    for name in tool.parameters.required:
        if name not in parsed:
            return f'invalid arguments: missing "{name}"'
        prop = properties.get(name)
        if prop is None:
            continue
        match (prop.kind, parsed_obj[name]):
            case (Kind.STRING, str()):
                pass
            case (Kind.STRING, _):
                return f'invalid arguments: "{name}" must be string'
            case (Kind.INTEGER, int()) if not isinstance(parsed_obj[name], bool):
                pass
            case (Kind.INTEGER, _):
                return f'invalid arguments: "{name}" must be integer'
            case (Kind.BOOLEAN, bool()):
                pass
            case (Kind.BOOLEAN, _):
                return f'invalid arguments: "{name}" must be boolean'
    return None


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

    # ---- 恢复与元数据 ----
    @classmethod
    def restore(cls, agent_id: int, records: list[Record]) -> Agent:
        agent = cls(agent_id)
        agent.records = list(records)
        for record in records:
            agent.next_id = _next_seq(agent.next_id, record.id)
            agent.next_turn_id = _next_seq(agent.next_turn_id, record.turn_id)
        return agent

    def set_cwd(self, cwd: str) -> None:
        self.cwd = cwd

    def set_title(self, title: str) -> None:
        self.meta.title = None if title == "" else title

    def set_archived(self, archived: bool) -> None:
        self.meta.archived = archived
        if archived:
            self.state = AgentState.ARCHIVED
        elif self.state is AgentState.ARCHIVED:
            self.state = AgentState.IDLE

    # ---- turn 生命周期 ----
    def begin_turn(self) -> int:
        if self.state is not AgentState.IDLE:
            raise AgentError("Busy")
        turn_id = self.next_turn_id
        self.next_turn_id += 1
        self.active_turn = ActiveTurn(turn_id)
        self.state = AgentState.PREPARING
        return turn_id

    def finish_turn(self, reason: StopReason) -> None:
        self.last_outcome = reason
        self.active_turn = None
        self.state = AgentState.IDLE

    def fail_persist(self, reason: StopReason) -> None:
        self.last_outcome = reason
        self.active_turn = None
        self.state = AgentState.IDLE

    def cancel(self) -> bool:
        if self.active_turn is not None:
            self.active_turn.cancel = True
            return True
        return False

    def turn_cancelled(self) -> bool:
        return self.active_turn is not None and self.active_turn.cancel

    def abort_turn(self, reason: StopReason) -> None:
        """强制回到 idle，仅用于准入反转。"""
        self.last_outcome = reason
        self.active_turn = None
        self.state = AgentState.IDLE

    def acknowledge(self) -> None:
        self.last_outcome = None

    def snapshot(self) -> Snapshot:
        return Snapshot(self.state, self.last_outcome, self.meta.archived)

    # ---- 记录 ----
    def append(self, turn_id: int, part: Part) -> None:
        parent_id = self.records[-1].id if self.records else None
        self.records.append(Record(id=self.next_id, parent_id=parent_id, turn_id=turn_id, part=part))
        self.next_id += 1

    def rollback_to(self, length: int) -> None:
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
        if self.state is AgentState.PREPARING and self.active_turn is not None:
            turn_id = self.active_turn.id
        else:
            try:
                turn_id = self.begin_turn()
            except AgentError as exc:
                return Failed(exc.kind)

        ctx = _TurnCtx(turn_id=turn_id, started_at=_now_ms(), start_len=len(self.records))

        while True:
            happened: _Event
            if self.state is AgentState.PREPARING:
                happened = self._preparing(ctx, model, input_text, control, tools)
            elif self.state is AgentState.MODELING:
                happened = self._modeling(ctx, model, observer, control)
            elif self.state is AgentState.TOOLING:
                happened = self._tooling(ctx, tools, observer, env, control)
            elif self.state is AgentState.CANCELLING:
                happened = _Event.TURN_STOPPED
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
                if happened is _Event.PREPARED:
                    self.state = AgentState.MODELING
                elif happened is _Event.CANCEL_REQUESTED:
                    self.state = AgentState.CANCELLING
                else:
                    self.state = AgentState.PERSISTING
            elif self.state is AgentState.MODELING:
                if happened is _Event.MODEL_RESPONSE:
                    has_calls = bool(ctx.response is not None and ctx.response.tool_calls)
                    self.state = AgentState.TOOLING if has_calls else AgentState.PERSISTING
                elif happened is _Event.RETRY:
                    pass
                elif happened is _Event.CANCEL_REQUESTED:
                    self.state = AgentState.CANCELLING
                else:
                    self.state = AgentState.PERSISTING
            elif self.state is AgentState.TOOLING:
                if happened is _Event.TOOL_RESULT:
                    self.state = AgentState.MODELING
                elif happened is _Event.CANCEL_REQUESTED:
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
    ) -> _Event:
        if control.cancelled() or self.turn_cancelled():
            self.rollback_to(ctx.start_len)
            ctx.terminal = Cancelled()
            return _Event.CANCEL_REQUESTED

        try:
            compact_if_needed(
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
                return _Event.CANCEL_REQUESTED
        except Exception:  # noqa: BLE001 - 压缩失败不阻塞对话
            pass

        self.append(ctx.turn_id, Input(input_text))
        last = self.records[-1]
        self.records[-1] = Record(last.id, last.parent_id, last.turn_id, last.part, created_at=ctx.started_at)
        ctx.has_input = True

        ctx.sent_tools = prepare_tools(tools)
        return _Event.PREPARED

    def _modeling(
        self,
        ctx: _TurnCtx,
        model: Model,
        observer: Observer,
        control: Control,
    ) -> _Event:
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
    ) -> _Event:
        if control.cancelled() or self.turn_cancelled():
            ctx.terminal = Cancelled()
            self._emit_reset(observer, ctx.attempt)
            return _Event.CANCEL_REQUESTED

        ctx.attempt += 1
        if observer.on_delta is not None:
            observer.on_delta(("attempt_start", ctx.attempt))
        proxy = _AttemptSink(observer.on_delta)
        request = Request(
            history=list(self.records),
            system=SYSTEM_PROMPT,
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
                return _Event.CANCEL_REQUESTED
            if exc.is_transient():
                ctx.retries += 1
                if ctx.retries < MAX_TRANSIENT_RETRIES:
                    return _Event.RETRY
            ctx.terminal = Failed(exc.kind)
            return _Event.TURN_STOPPED

        ctx.response = response
        if control.cancelled() or self.turn_cancelled():
            self._emit_reset(observer, ctx.attempt)
            ctx.terminal = Cancelled()
            return _Event.CANCEL_REQUESTED
        ctx.retries = 0
        proxy.flush_reasoning(response)
        outcome = self._classify(ctx, observer)

        match outcome:
            case _Outcome.REJECTED:
                self._emit_reset(observer, ctx.attempt)
            case _Outcome.HELD:
                pass  # 正文被扣住，等 complete_task 定稿
            case _Outcome.ACCEPTED if ctx.terminal is not None:
                proxy.flush_final(response)  # 终止响应只交付最终报告
            case _Outcome.ACCEPTED:
                proxy.flush()
                proxy.finish(response)
            case _:
                proxy.flush()
                proxy.finish(response)

        if ctx.terminal is not None:
            ctx.response = None
            return _Event.TURN_STOPPED
        if outcome is not _Outcome.ACCEPTED:
            ctx.response = None
            return _Event.RETRY
        return _Event.MODEL_RESPONSE

    def _tooling(
        self,
        ctx: _TurnCtx,
        tools: Sequence[Tool],
        observer: Observer,
        env: Env,
        control: Control,
    ) -> _Event:
        calls = ctx.response.tool_calls if ctx.response is not None else ()
        for call in calls:
            if control.cancelled() or self.turn_cancelled():
                ctx.terminal = Cancelled()
                return _Event.CANCEL_REQUESTED
            self._dispatch(tools, ctx.turn_id, call, observer, env)
        ctx.response = None
        return _Event.TOOL_RESULT

    def _dispatch(
        self,
        tools: Sequence[Tool],
        turn_id: int,
        call: Call,
        observer: Observer,
        env: Env,
    ) -> None:
        tool = next((tool for tool in tools if tool.name == call.name), None)
        if tool is None:
            self._record_tool_result(turn_id, observer, call.id, "tool not found", True)
            return
        if observer.on_tool is not None:
            observer.on_tool(("call", call))
        message = validate_arguments(tool, call.arguments)
        if message is not None:
            self._record_tool_result(turn_id, observer, call.id, message, True)
            return
        try:
            result = tool.invoke(call, env)
        except Exception as exc:  # noqa: BLE001 - 工具失败只回写结果，不中断 turn
            self._record_tool_result(turn_id, observer, call.id, f"tool failed: {exc.__class__.__name__}", True)
            return
        self._record_tool_result(turn_id, observer, result.call_id, result.output, result.failed)

    def _record_tool_result(self, turn_id: int, observer: Observer, call_id: str, output: str, failed: bool) -> None:
        result = Result(call_id, output, failed)
        if observer.on_tool is not None:
            observer.on_tool(("result", result))
        self.append(turn_id, ToolResultPart(result))

    # ---- 完成分类、纠正与重试 ----
    def _classify(self, ctx: _TurnCtx, observer: Observer) -> _Outcome:
        assert ctx.response is not None
        response = ctx.response
        completion = first_completion_call(response.tool_calls)

        if completion is not None:
            if len(response.tool_calls) != 1:
                return self._reject_batch(ctx, observer, REMINDER_BATCH_REJECTED)
            if not is_complete_arguments(response.tool_calls[completion].arguments):
                return self._reject_batch(ctx, observer, REMINDER_EMPTY_ARGUMENTS)
            if has_visible_text(response.text):
                ctx.candidate = None
                self._commit(ctx, observer, final=True)
                ctx.terminal = Completed()
                return _Outcome.ACCEPTED
            if ctx.candidate is not None:
                self._commit(ctx, observer, final=True)
                self._promote_candidate(ctx, observer)
                ctx.terminal = Completed()
                return _Outcome.ACCEPTED
            return self._reject_batch(ctx, observer, REMINDER_FINAL_MISSING)

        if not response.tool_calls:
            if not has_visible_text(response.text):
                self._commit(ctx, observer, final=False)
                self._correct(ctx, REMINDER_FINAL_MISSING)
                return _Outcome.CORRECTED
            self._release_candidate(ctx, observer)
            self._commit(ctx, observer, final=False)
            self._hold_candidate(ctx)
            self._correct(ctx, REMINDER_FINAL_MISSING)
            return _Outcome.HELD

        self._release_candidate(ctx, observer)
        self._commit(ctx, observer, final=False)
        ctx.corrections = 0
        ctx.reminder = None
        return _Outcome.ACCEPTED

    def _hold_candidate(self, ctx: _TurnCtx) -> None:
        ctx.candidate = self.records[-1].id

    def _candidate_text(self, candidate: int) -> str | None:
        for record in self.records:
            if record.id != candidate:
                continue
            match record.part:
                case Assistant(text) | Final(text):
                    return text
                case _:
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
        match self.records[at].part:
            case Assistant(text):
                pass
            case _:
                raise AgentError("InvalidCandidate")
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

    def _reject_batch(self, ctx: _TurnCtx, observer: Observer, reminder: str) -> _Outcome:
        assert ctx.response is not None
        for call in ctx.response.tool_calls:
            self.append(ctx.turn_id, ToolCallPart(call))
        for call in ctx.response.tool_calls:
            if observer.on_tool is not None:
                observer.on_tool(("call", call))
            self._record_tool_result(ctx.turn_id, observer, call.id, reminder, True)
        self._correct(ctx, reminder)
        return _Outcome.REJECTED

    def _commit(self, ctx: _TurnCtx, observer: Observer, *, final: bool) -> None:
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
                        self._record_tool_result(ctx.turn_id, observer, call.id, COMPLETE_ACCEPTED, False)
                if has_visible_text(response.text):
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
        self.finish_turn(reason)
        return Turn(reason, self.records[history_start:])
