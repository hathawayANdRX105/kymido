"""Agent loop：会话记录历史 + 驱动它的状态机循环。

完成语义与纯规则在 `completion.py`，工具调度在 `tool_dispatch.py`。
- 上游瞬断（不完整流/读失败/超时/截断）有界重试 3 次并广播 response_reset；
  失败/被拒响应从不落盘、从不派发工具。
- 纠正通过下一请求的 system 提醒传达，不伪造用户消息或改写历史。
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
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
from g1_harness_context import compact_if_needed, compact_in_turn, estimate_tokens, last_summary
from g1_harness_storage.checkpoint.id import uuid7
from g1_harness_storage.checkpoint.store import Store as CheckpointStore
from g1_harness_storage.checkpoint.types import Origin
from g1_harness_tools.assembly.gating import FLAG_COMPACTED, ToolsetSpec, resolve_turn_tools
from g1_harness_tools.context.state import DeclaredSegment
from g1_harness_tools.goal import GOAL_NAME, ITEM_FOCUS, ITEM_GOAL, ITEM_SWITCH, GoalTool, parse_segment_line
from g1_prompt import HISTORY_COMPACTED_NOTE, Prompt, goal_reminder
from g1_state import View as StateView

from . import checkpointing, compaction_session
from .checkpointing import Frame as CheckpointFrame
from .completion import (
    COMPLETE_ACCEPTED,
    MAX_PROTOCOL_CORRECTIONS,
    MAX_TRANSIENT_RETRIES,
    REMINDER_BATCH_REJECTED,
    REMINDER_EMPTY_ARGUMENTS,
    REMINDER_FINAL_MISSING,
    ResponseVerdict,
    completion_arguments_ok,
    first_completion_call,
    has_visible_text,
    is_completion_call,
    prepare_tools,
)
from .tool_dispatch import dispatch, record_tool_result
from g2_harness_runtime.middleware.contract import CallContext
from g2_harness_runtime.middleware.pipeline import default_stages

_LOGGER = logging.getLogger(__name__)

# 连续工具调用失败达到这个次数 → 下一次请求带提醒（别重复瞎调，先看工具描述/参数）。
MAX_CONSECUTIVE_TOOL_FAILURES = 3
REMINDER_TOOL_FAILURES = (
    "[system] The last 3 tool calls failed in a row. Do not repeat the same call: re-read the tool's "
    "description with help(action=\"query\", tool=\"<name>\") (full description, examples and parameter "
    "table), check which arguments are required, and omit optional arguments instead of passing empty strings."
)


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
    # 连续工具调用失败的次数（成功一次清零）；>= 3 时下一次请求带提醒。
    tool_failures: int = 0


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


def _load_declared_segments(storage: Any, agent_id: int, from_seq: int, to_seq: int) -> tuple[DeclaredSegment, ...]:
    """读取已落库且区间落在本次压缩范围内的声明段（声明优先）。

    segments 行是 (item_type, text, until_id)：goal / focus 类型的行按标题最新
    状态各成一个声明段（同一标题的 active/superseded/cancelled 状态行都封到
    同一个 head，投影只保留每标题的最新一行，区间 [prev_until+1, latest.until]），
    focus 行带**持久**焦点 id（行文本 `focus#N[…]` 里的 N，模型用 [focus=K] 引用；
    旧行没有 #N 时按标题首现序补派生 id），
    goal 行不带。segment 类型的行（内部会话产物）按出现顺序重建区间。switch 行
    不占区间，只把下一段的起点推到它的 until（切换/取消记录是段边界锚点）。
    until 为 None 的行不携带区间，跳过。范围交集判定用半开区间相交。被取消的
    焦点（status=cancelled）是封闭的历史片段：不占「已声明待保留」，但作为一段
    note 带 [cancelled] 标记的声明段交给内部会话（压缩模型要看到这段工作被取消过）。
    """
    # title -> (until, text)；同一 until（同一 head 上、同一 turn 内连续切换的多个焦点）会
    # 归到同一段：投影时把它们的 note 合并，避免前面的焦点被后面的覆盖而丢失。
    latest_by_title: dict[str, tuple[int, str]] = {}
    title_order: list[str] = []
    segment_rows: list[tuple[int, str]] = []  # (until, text)
    for row in storage.load_segments(agent_id):
        if row.item_type == ITEM_SWITCH:
            # 切换/取消记录不占区间，只在重建时当作段边界。
            continue
        if row.item_type == ITEM_GOAL:
            # 主线目标：按「状态」归组（active / done / cancelled 各成一段），
            # 这样取消/完成的目标也作为封闭的历史片段交给压缩模型，而不是消失。
            parsed = parse_segment_line(ITEM_GOAL, row.text)
            if parsed is None or row.until_id is None:
                continue
            key = f"__goal__{parsed.status}"
            if key not in latest_by_title:
                title_order.append(key)
            latest_by_title[key] = (row.until_id, row.text)
            continue
        if row.item_type == ITEM_FOCUS:
            if row.until_id is None:
                continue
            title = _parse_focus_title(row.text)
            if title is None:
                continue
            key = f"__focus__{_focus_id_of(row.text)}" if _focus_id_of(row.text) is not None else title
            if key not in latest_by_title:
                title_order.append(key)
            latest_by_title[key] = (row.until_id, row.text)
            continue
        if row.item_type == "segment" and row.until_id is not None:
            segment_rows.append((row.until_id, row.text))
    # 区间重建：标题段按声明顺序取「最新一行」的 until；switch 行把下一段的
    # 起点推到它的 until（段边界锚点，与旧行为一致）。focus 行的焦点 id 按
    # title_order 里 focus 标题的出现序（1 起，与 goal 工具 _focus_rows 同口径）。
    focus_number = 0
    declared: list[DeclaredSegment] = []
    prev_until = 0
    switch_bounds = [
        row.until_id for row in storage.load_segments(agent_id) if row.item_type == ITEM_SWITCH and row.until_id is not None
    ]
    bounds_iter = iter(switch_bounds)
    next_bound = next(bounds_iter, None)
    pending_notes: list[str] = []
    for title in title_order:
        end, text = latest_by_title[title]
        if pending_notes:
            text = " ; ".join([*pending_notes, text])[:400]
            pending_notes = []
        persistent = _focus_id_of(text)
        # 当前 active 的焦点一直延伸到本次压缩范围末尾（它的最新一行只记到声明时的 head）。
        if "[active]" in text and not title.startswith("__goal__") and end < to_seq:
            end = to_seq
        # switch 边界先于本段终点出现时，边界推进段起点。
        while next_bound is not None and next_bound < end:
            prev_until = max(prev_until, next_bound)
            next_bound = next(bounds_iter, None)
        start = prev_until + 1
        prev_until = max(prev_until, end)
        if start > end:
            # 空区间：同一 head 上连续切换的焦点没有 record 区间。note 挂到上一段
            # （没有上一段就挂到下一段），不能因为区间为空就丢掉这个焦点。
            if declared:
                prev = declared[-1]
                declared[-1] = DeclaredSegment(
                    from_seq=prev.from_seq, to_seq=prev.to_seq, note=f"{prev.note} ; {text}"[:400], focus_id=prev.focus_id,
                )
            else:
                # 没有上一段可挂：记成待合并，挂到下一段；如果到最后都没有下一段，
                # 就在收尾时补一段（见函数末尾），不能吞掉这段历史。
                pending_notes.append(text)
            continue
        if start <= to_seq and from_seq <= end:
            if title.startswith("__goal__"):
                declared.append(DeclaredSegment(from_seq=start, to_seq=end, note=text))
            else:
                # focus：id 用行文本里的持久 id；旧行没有 id 时退回「标题首现序」派生的编号。
                focus_number += 1
                note = text if len(text) <= 200 else text[:200] + " […truncated]"
                declared.append(DeclaredSegment(from_seq=start, to_seq=end, note=note, focus_id=persistent if persistent is not None else focus_number))
    for end, text in segment_rows:
        if end <= prev_until:
            continue  # 迟到的低 until 段行（落后于 switch 边界）不重建坏区间。
        start = prev_until + 1
        prev_until = max(prev_until, end)
        if start > end:
            # 空区间：同一 head 上连续切换的焦点没有 record 区间。note 挂到上一段
            # （没有上一段就挂到下一段），不能因为区间为空就丢掉这个焦点。
            if declared:
                prev = declared[-1]
                declared[-1] = DeclaredSegment(
                    from_seq=prev.from_seq, to_seq=prev.to_seq, note=f"{prev.note} ; {text}"[:400], focus_id=prev.focus_id,
                )
            else:
                # 没有上一段可挂：记成待合并，挂到下一段；如果到最后都没有下一段，
                # 就在收尾时补一段（见函数末尾），不能吞掉这段历史。
                pending_notes.append(text)
            continue
        if start <= to_seq and from_seq <= end:
            note = text if len(text) <= 200 else text[:200] + " […truncated]"
            declared.append(DeclaredSegment(from_seq=start, to_seq=end, note=note))
    # 还有没挂出去的 note（整段都在同一 head 上、没有前一段）：补一段覆盖本次范围，
    # 否则这段历史不会有任何段指向它（压缩模型看不到）。
    if pending_notes:
        note = " ; ".join(pending_notes)[:400]
        if declared:
            prev = declared[-1]
            declared[-1] = DeclaredSegment(
                from_seq=prev.from_seq, to_seq=prev.to_seq, note=f"{prev.note} ; {note}"[:400], focus_id=prev.focus_id,
            )
        elif from_seq <= to_seq:
            declared.append(DeclaredSegment(from_seq=from_seq, to_seq=to_seq, note=note))
    return tuple(declared)


# 行文本的解析口径在 g1_harness_tools.goal.parse_segment_line（写方与读方共用一份），
# 这里不再自己写正则，避免两处格式漂移。
def _parse_focus_title(text: str) -> str | None:
    """从 focus 行文本取标题；非 focus 行返回 None（兼容无 id 的旧行）。"""
    parsed = parse_segment_line(ITEM_FOCUS, text)
    return parsed.title if parsed is not None else None


def _focus_id_of(text: str) -> int | None:
    """focus 行文本里的持久 id（`focus#3[…]`）；旧行没有 id 返回 None。"""
    parsed = parse_segment_line(ITEM_FOCUS, text)
    return parsed.focus_id if parsed is not None else None


def _now_ms() -> int:
    """当前毫秒时间戳（记录 created_at 用）。"""
    return int(time.time() * 1000)


def _model_failure_text(exc: ModelCallError) -> str:
    """模型调用失败的文字：细节与 kind 不同时保留细节，便于界面显示上游错误。"""
    detail = str(exc)
    if detail and detail != exc.kind:
        return f"{exc.kind}: {detail}"
    return exc.kind


def _next_seq(current: int, seen: int) -> int:
    """下一个可用序号：取 current 与 seen + 1 的较大者（恢复时推进 next_id）。"""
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
        """构造一个空会话（IDLE、无记录）；storage 由调度层注入。"""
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
        # 工具门控声明；None 表示静态 tools 表全部可用（旧行为）。
        self.toolset_spec: ToolsetSpec | None = None
        # 内部压缩会话开关：启用后 S3/S5 走白名单工具会话（否则单发 prompt 旧路径）。
        self.compaction_session_enabled = False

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
                session_runner=self._compaction_session_runner(),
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

        # 本 turn 暴露的工具：有门控声明时按当前历史求值 flags，否则静态全量。
        # internal 会话（压缩编排）的工具白名单不再在这里收口：由 RiskGuard
        # 中间件在 dispatch 层拦截（见 _tooling），sent_tools 仍全量下发。
        if self.toolset_spec is not None:
            flags = {FLAG_COMPACTED: last_summary(self.records) is not None}
            tools = resolve_turn_tools(self.toolset_spec, tools, flags)
        # 完成调用就是 goal(action="done")：goal 是常驻工具，没有额外的控制工具要注入。
        ctx.sent_tools = prepare_tools(tools)
        # 常驻工具（help）要看本 turn 真正可用的工具表：把 sent_tools 绑给它。
        for item in ctx.sent_tools:
            bind = getattr(item, "bind", None)
            if callable(bind):
                bind(ctx.sent_tools)
        return _Transition.PREPARED

    def _compaction_session_runner(self) -> Callable[..., Any] | None:
        """内部压缩会话 runner：显式启用且 Storage 可用时注入。

        runner 包装 compaction_session.run：成功后把 segment/item 行写进 Storage
        （commit 握手已由内部会话完成）；Summary 检查点由 compact_if_needed 统一
        append。返回 None 表示本 turn 走单发 prompt 的旧路径。
        """
        if self.storage is None or not self.compaction_session_enabled:
            return None

        def runner(model: Any, history: Any, from_index: int, to_index: int, until: int, instruction: str, control: Control, max_rounds: int = 12) -> Any:
            # 声明优先：已落库且区间落在本次压缩范围内的 goal/focus 段直接落库，
            # 内部会话只负责没有声明覆盖的区间（prompt 里说明哪些段已声明）。
            declared = _load_declared_segments(self.storage, self.id, from_index, to_index)
            # goal/focus 当前状态（goal 行 + focus 栈）：压缩时没完成的 goal/focus
            # 要在内部会话 prompt 里提醒模型带进交接（不能让压缩把未完成工作丢掉）。
            goal_state = GoalTool(self.storage, self.id).list_text()
            # 转录出参：无论 commit 成败（含轮数耗尽 / commit 被拒 / 模型失败）都落库。
            transcript: list[Record] = []
            outcome = compaction_session.run(
                model, list(history), from_index, to_index, until, instruction, control,
                max_rounds=max_rounds, declared=declared, transcript_out=transcript, goal_state=goal_state,
            )
            if transcript:
                try:
                    self.storage.add_internal_transcript(self.id, transcript)
                except Exception:  # noqa: BLE001 - 转录失败不影响压缩结果
                    _LOGGER.warning("internal transcript save failed", exc_info=True)
            if outcome is None:
                return None
            # 结构化 section 落库（context_sections 表，until=检查点 seq）：可查、
            # 与 Summary 定稿同源。refs 里是校验过的 [seq=N]/[focus=K] 引用。
            if outcome.sections:
                try:
                    self.storage.add_context_sections(
                        self.id, outcome.summary.until, outcome.sections,
                    )
                except Exception:  # noqa: BLE001 - sections 落库失败不影响压缩产物
                    _LOGGER.warning("context sections save failed", exc_info=True)
            return outcome.summary

        return runner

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

        # turn 内压缩：长任务（如终端任务）在同一 turn 里反复调工具，_preparing
        # 只跑在 turn 开始前；这里在每次模型请求前按阈值检查，够大就切掉较早
        # 部分写检查点（尾部留 in_turn_keep_tokens 原文）。压缩失败不阻塞对话。
        try:
            if compact_in_turn(
                model, self.records, ctx.turn_id, self.context_options, control,
                self.append, session_runner=self._compaction_session_runner(),
            ):
                self._save_checkpoint(
                    CheckpointFrame(origin=Origin.UPDATE, turn_id=ctx.turn_id,
                                    record_id=self.records[-2].id if len(self.records) > 1 else 0,
                                    compacted=True)
                )
        except ModelCallError as exc:
            if exc.kind == "Cancelled":
                ctx.terminal = Cancelled()
                return _Transition.CANCEL_REQUESTED
        except Exception:  # noqa: BLE001 - 压缩失败不阻塞对话
            pass

        try:
            system_prompt = self.prompt.render(self._state_view(ctx.turn_id))
            # 压缩后的一次性事实：动态渲染未追加时在这里补（对静态 Prompt 也生效）。
            if HISTORY_COMPACTED_NOTE not in system_prompt and last_summary(self.records) is not None:
                system_prompt = f"{system_prompt}\n\n{HISTORY_COMPACTED_NOTE}"
            # goal/focus 条件提醒（每 turn 现拼，不写 records）：有 goal 工具、且还没声明过
            # goal 或距上次 goal 调用已过 interval 个工具调用时补一行。
            if any(tool.name == GOAL_NAME for tool in ctx.sent_tools):
                recent: list[str] = []
                target_line = ""
                if self.storage is not None:
                    try:
                        goal_tool = GoalTool(self.storage, self.id)
                        recent = goal_tool.recent_focus_lines(20)
                        target_line = goal_tool.target_line()
                    except Exception:  # noqa: BLE001 - 提醒读不到目标/focus 不影响请求
                        recent, target_line = [], ""
                note = goal_reminder(
                    self.records,
                    budget_tools=self.context_options.focus_budget_tools,
                    extend_tools=self.context_options.focus_extend_tools,
                    interval=self.context_options.goal_reminder_interval,
                    target_line=target_line,
                    recent_focuses=recent,
                )
                if note is not None and note not in system_prompt:
                    system_prompt = f"{system_prompt}\n\n{note}"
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
                pass  # 正文被扣住，等完成调用（goal done）定稿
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
        middlewares = (
            tuple(self.toolset_spec.middlewares) if self.toolset_spec is not None and self.toolset_spec.middlewares is not None else default_stages()
        )
        for call_index, call in enumerate(calls):
            if control.cancelled() or self.turn_cancelled():
                ctx.terminal = Cancelled()
                return _Transition.CANCEL_REQUESTED
            # 统一调度入口：扁平 pipeline（RiskGuard/LoopGuard/FocusGuard 按序拦截，拒绝短路）。
            # 派发用本 turn 实际下发的工具集 ctx.sent_tools（含按 gate 解锁的 goal /
            # session_history）——不是 run 传入的静态 tools，否则解锁的 extra tool
            # 模型调了会得到 tool not found。
            result = dispatch(
                call, ctx.sent_tools,
                CallContext(session_id=self.id, turn_id=ctx.turn_id, round=ctx.attempt, internal=control.internal, call_index=call_index),
                env, middlewares,
            )
            if result.failed:
                ctx.tool_failures += 1
            else:
                ctx.tool_failures = 0
            record_tool_result(self.append, ctx.turn_id, observer, result.call_id, result.output, result.failed)
        # 连续 3 次工具调用失败：下一次请求带一条 reminder（别瞎调，先看工具描述/help）。
        if ctx.tool_failures >= MAX_CONSECUTIVE_TOOL_FAILURES:
            ctx.reminder = REMINDER_TOOL_FAILURES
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
            if not completion_arguments_ok(response.tool_calls[completion]):
                return self._reject_batch(ctx, observer, REMINDER_EMPTY_ARGUMENTS)
            if has_visible_text(response.text):
                ctx.candidate = None
                self._commit(ctx, observer, final=True)
                ctx.terminal = Completed()
                return ResponseVerdict.ACCEPTED
            if ctx.candidate is not None:
                self._commit(ctx, observer, final=True)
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
                    if is_completion_call(call):
                        if observer.on_tool is not None:
                            observer.on_tool(("call", call))
                        message = COMPLETE_ACCEPTED
                        failed = False
                        if call.name == GOAL_NAME:
                            # goal(action="done")：执行 goal 工具把 active goal/focus 标 done。
                            tool = next((item for item in ctx.sent_tools if item.name == GOAL_NAME), None)
                            if tool is not None:
                                res = tool.invoke(call, Env("."))
                                message = res.output
                                failed = res.failed
                        record_tool_result(self.append, ctx.turn_id, observer, call.id, message, failed)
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
            # turn 已原子落盘，记录边界就是最后一条记录；这一帧是恢复锚点。
            turn_id = self.active_turn.id if self.active_turn is not None else 0
            self._save_checkpoint(CheckpointFrame(origin=Origin.STEP, turn_id=turn_id))
        self.finish_turn(reason)
        return Turn(reason, self.records[history_start:])
