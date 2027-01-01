"""模型请求契约：Agent 与模型实现之间的唯一接口（不含任何 HTTP/SSE 实现）。

Python 版简化：只有一条路径（进程内网关）。`ModelRequest` 去掉
base_url/api_key/headers/supports_vision 等直连字段；`sink` 是普通回调。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from .record import Record

from .context_options import Options
from .tool_contract import Call as ToolCall
from .tool_contract import Tool


class Thinking(Enum):
    """模型思考程度；wire() 返回线上字段值（off 不发字段）。"""
    OFF = "off"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"
    ULTRA = "ultra"

    def wire(self) -> str | None:
        """线上取值：off 返回 None，其余返回枚举值。"""
        return None if self is Thinking.OFF else self.value

    @classmethod
    def parse(cls, text: str) -> Thinking | None:
        """从线上文本解析思考程度；未知值返回 None。"""
        for item in cls:
            if item.value == text:
                return item
        return None


@dataclass(frozen=True, slots=True)
class RequestConfig:
    """单次请求的模型覆盖；字段为 None 时回落到进程配置。"""

    model: str | None = None
    context_window: int | None = None
    output_max: int = 0
    thinking: Thinking = Thinking.OFF


# 增量输出的种类：
#   text / reasoning —— 原生适配器只发这两种；
#   final            —— 最终报告增量（与落盘的 Part.final 对应）；
#   attempt_start / attempt_reset —— 模型尝试 id（失败/被拒时临时增量作废）。
Delta = tuple[Literal["text", "reasoning"], str] | tuple[Literal["attempt_start", "attempt_reset"], int]
DeltaSink = Callable[[Delta], None]


@dataclass(frozen=True, slots=True)
class Request:
    """一次模型请求：历史、系统提示、工具、增量回调与上下文参数。"""
    history: Sequence[Record]
    system: str = ""
    tools: Sequence[Tool] = ()
    # 运行时协议纠正，不伪造持久化用户输入。
    reminder: str | None = None
    # 边收边通知增量；None 时行为与非流式完全一致。
    sink: DeltaSink | None = None
    # 压缩策略参数（窗口/阈值）。
    context_options: Options = field(default_factory=Options)
    # 本轮覆盖进程默认的模型端点与思考程度。
    request_config: RequestConfig | None = None


@dataclass(frozen=True, slots=True)
class Usage:
    """上游报告的 token 用量（纯计数，缺失表示上游未给出真实用量）。"""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Response:
    """模型响应：正文、思维链、工具调用、上游用量与协议终态。"""
    text: str
    # 思维链（reasoning_content 或 reasoning）。只展示与落盘，不回传。
    reasoning: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    # 上游报告的 token 用量；None 表示上游未提供，不能当零用量。
    usage: Usage | None = None
    # 协议终态（已归一化）：stop = 模型自然结束、tool_calls = 调了工具、
    # length = 被 max_tokens 截断、content_filter = 被过滤。解析层已保证
    # 「tool_calls ⇔ 调用非空」，所以 stop 一定没有调用。None = 协议没给。
    # 用途：区分「模型自己觉得答完了」与「等工具回来」——stop 带正文而不带
    # report 是「提前返回 stop」的唯一信号，服务层看不到。
    finish_reason: str | None = None


# 上游失败分类。Agent 只对 transient 一组有界重试：
# IncompleteStream（EOF 无 [DONE]）、ReadFailed（读/重置/超时）、
# Truncated（finish_reason=length）。Cancelled/Failed 永不静默重试。
CallErrorName = Literal[
    "Failed",
    "Cancelled",
    "IncompleteStream",
    "ReadFailed",
    "ResponseReset",
    "Timeout",
    "Truncated",
    "AuthenticationFailed",
    "UpstreamUnavailable",
]

TRANSIENT_ERRORS: frozenset[str] = frozenset(
    {"IncompleteStream", "ReadFailed", "ResponseReset", "Timeout", "Truncated", "UpstreamUnavailable"}
)


class ModelCallError(Exception):
    """上游失败；`kind` 是 CallErrorName 中的一个。"""

    def __init__(self, kind: CallErrorName, detail: str = "") -> None:
        super().__init__(detail or kind)
        self.kind = kind

    def is_transient(self) -> bool:
        """该错误是否属于可重试的瞬时错误。"""
        return self.kind in TRANSIENT_ERRORS


class Model(Protocol):
    """模型实现必须提供的单次请求接口。"""

    def request(self, value: Request) -> Response:
        """发起一次模型请求；失败抛 ModelCallError。"""
        ...


class ModelSession(Protocol):
    """每个 turn 独占的模型会话：模型、取消与关闭。"""

    @property
    def model(self) -> Model:
        """返回底层模型实现。"""
        ...

    def cancel(self) -> None:
        """请求取消当前会话进行中的请求。"""
        ...

    def close(self) -> None:
        """释放会话资源。"""
        ...


class ModelFactory(Protocol):
    """按 turn 的 RequestConfig 创建模型会话的工厂。"""

    def create(self, config: RequestConfig) -> ModelSession:
        """按请求配置创建模型会话。"""
        ...
