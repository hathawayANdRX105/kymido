"""会话记录、状态机与观察者共享类型。

`Record.part` 用带标签的 dataclass（而非自由形式的 union）表示，与 SQLite
`entries.kind` / `payload` 的编码一一对应（见 g1_harness_storage.codec）。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Literal

from .model_contract import RequestConfig
from .tool_contract import Call as ToolCall
from .tool_contract import Result as ToolResult


# ---- StopReason ----
@dataclass(frozen=True, slots=True)
class Completed:
    """turn 正常完成（调用了完成调用 goal(action="done") 并给出最终报告）。"""
    pass


@dataclass(frozen=True, slots=True)
class Cancelled:
    """turn 被取消。"""
    pass


@dataclass(frozen=True, slots=True)
class MaxIters:
    """历史库兼容：不再产生，只用于读取旧 turn。"""


@dataclass(frozen=True, slots=True)
class FinalMissing:
    """完成握手/最终报告纠正耗尽，没有可确认的最终报告。"""
    pass


@dataclass(frozen=True, slots=True)
class Failed:
    """turn 因错误失败，message 为错误文本。"""
    message: str


StopReason = Completed | Cancelled | MaxIters | FinalMissing | Failed

_STATUS_COMPLETED = "completed"
_STATUS_CANCELLED = "cancelled"
_STATUS_MAX_ITERS = "max_iters"
_STATUS_FINAL_MISSING = "final_missing"
_STATUS_FAILED = "failed"


_STATUS_BY_REASON: dict[type[object], str] = {
    Completed: _STATUS_COMPLETED,
    Cancelled: _STATUS_CANCELLED,
    MaxIters: _STATUS_MAX_ITERS,
    FinalMissing: _STATUS_FINAL_MISSING,
    Failed: _STATUS_FAILED,
}


def stop_status(reason: StopReason) -> str:
    """StopReason → 落盘/线上的状态词（completed / cancelled / failed ...）。"""
    return _STATUS_BY_REASON[type(reason)]


class AgentState(Enum):
    """Agent 状态机的状态。"""
    IDLE = "idle"
    PREPARING = "preparing"
    MODELING = "modeling"
    TOOLING = "tooling"
    CANCELLING = "cancelling"
    PERSISTING = "persisting"
    ARCHIVED = "archived"


# ---- Part：记录的种类与载荷 ----
@dataclass(frozen=True, slots=True)
class Input:
    """用户输入记录。"""
    text: str


@dataclass(frozen=True, slots=True)
class Reasoning:
    """模型返回的思维链（只展示与落盘，不回传）。"""
    text: str


@dataclass(frozen=True, slots=True)
class Assistant:
    """模型返回的正文（尚未定稿为最终报告）。"""
    text: str


@dataclass(frozen=True, slots=True)
class Final:
    """完成握手后的最终报告：一个 turn 有且只有一条。"""

    text: str


@dataclass(frozen=True, slots=True)
class ToolCallPart:
    """模型发起的一次工具调用记录。"""
    call: ToolCall


@dataclass(frozen=True, slots=True)
class ToolResultPart:
    """一次工具调用的结果记录。"""
    result: ToolResult


@dataclass(frozen=True, slots=True)
class Summary:
    """压缩检查点：`id <= until` 的记录已由 `text` 摘要取代。"""

    until: int
    text: str


@dataclass(frozen=True, slots=True)
class TurnEnd:
    """turn 终态记录。"""
    reason: StopReason


Part = Input | Reasoning | Assistant | Final | ToolCallPart | ToolResultPart | Summary | TurnEnd


@dataclass(frozen=True, slots=True)
class Record:
    """会话历史里的一条记录：序号、父链、turn 与载荷。"""
    id: int
    parent_id: int | None
    turn_id: int
    part: Part
    # 消息级稳定标识（UUIDv7 文本），不参与 id/parent_id 记录链；旧记录为 None。
    uuid: str | None = None
    # 实际创建时间（毫秒）；0 表示旧记录或非运行时记录，由存储层回填当前时间。
    created_at: int = 0


# ---- 观察者 ----
ToolEvent = tuple[Literal["call"], ToolCall] | tuple[Literal["result"], ToolResult]
ToolObserver = Callable[[ToolEvent], None]
Delta = tuple[Literal["text", "reasoning", "final"], str] | tuple[Literal["attempt_start", "attempt_reset"], int]


@dataclass(slots=True)
class ActiveTurn:
    """当前 turn 的执行载体：turn 序号与取消位。"""

    id: int
    cancel: bool = False
    started_at: int = 0


@dataclass(slots=True)
class SessionMeta:
    """会话元数据的运行时缓存；持久化事实仍以 Storage 为准。"""

    title: str | None = None
    archived: bool = False
    workspace_id: int | None = None
    last_active_at: int | None = None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """给观察层读的状态快照。"""

    state: AgentState
    last_outcome: StopReason | None
    archived: bool


@dataclass(slots=True)
class Observer:
    """一个 turn 期间的上行观察者：模型增量与工具事件。都是观察，不参与控制流。"""

    on_delta: Callable[[Delta], None] | None = None
    on_tool: ToolObserver | None = None


@dataclass(slots=True)
class Control:
    """turn 级控制：取消标志由外层持有，Agent 只在安全点检查。"""

    cancelled: Callable[[], bool] = lambda: False
    # 本轮模型覆盖；None 表示使用进程默认配置。
    model_config: RequestConfig | None = None
    # 内部会话标记：True 时 prepare_tools 只暴露内部白名单工具（压缩会话编排用）。
    internal: bool = False
