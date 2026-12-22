"""协议无关的中间表示（IR）：请求、响应与流事件。

各家协议（OpenAI chat / responses、Anthropic messages、Gemini、passthrough）只在
自己的 codec 里与本格式互转；跨协议转发永远是 `src.decode → IR → dst.encode` 两跳。
`extra` 是未知字段的逃生舱：解码时原样保留，编码时尽量带回。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal


class Protocol(StrEnum):
    """支持的协议格式。"""

    CHAT = "chat"
    RESPONSES = "responses"
    MESSAGES = "messages"
    GEMINI = "gemini"
    PASSTHROUGH = "passthrough"


class Role(StrEnum):
    """统一的消息角色。"""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass(frozen=True, slots=True)
class ToolCallIR:
    """模型发起的一次工具调用（arguments 是 JSON 文本）。"""

    id: str
    name: str
    arguments: str = "{}"


@dataclass(frozen=True, slots=True)
class MessageIR:
    """一条统一消息：文本内容 + 可选工具调用 / 工具结果关联。"""

    role: Role
    content: str = ""
    tool_calls: tuple[ToolCallIR, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True, slots=True)
class ToolSpecIR:
    """工具的 JSON Schema 声明。"""

    name: str
    description: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RequestIR:
    """一次模型请求的协议无关表示。"""

    model: str
    system: str = ""
    messages: tuple[MessageIR, ...] = ()
    tools: tuple[ToolSpecIR, ...] = ()
    max_tokens: int | None = None
    temperature: float | None = None
    tool_choice: str | None = None
    stream: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class UsageIR:
    """token 用量（各协议字段名不同，统一到这里）。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True, slots=True)
class ResponseIR:
    """一次完整（非流式或流累积后）响应的协议无关表示。"""

    text: str = ""
    reasoning: str | None = None
    tool_calls: tuple[ToolCallIR, ...] = ()
    finish_reason: str | None = None
    usage: UsageIR | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class StreamKind(StrEnum):
    """流事件的统一种类。"""

    TEXT = "text"
    REASONING = "reasoning"
    TOOL_CALL = "tool_call"
    FINISH = "finish"
    USAGE = "usage"


@dataclass(frozen=True, slots=True)
class StreamEventIR:
    """一条流事件：文本/思维链增量、工具调用、终态或用量。"""

    kind: StreamKind
    text: str = ""
    tool_call: ToolCallIR | None = None
    finish_reason: str | None = None
    usage: UsageIR | None = None
    index: int = 0


@dataclass(frozen=True, slots=True)
class DecodedStream:
    """一条流式行的解码结果：IR 事件、是否结束与同行的后续事件。"""

    event: StreamEventIR | None = None
    done: bool = False
    following: tuple[StreamEventIR, ...] = ()

    def events(self) -> tuple[StreamEventIR, ...]:
        """按顺序返回本行产出的全部 IR 事件（主事件在前，后续事件在后）。"""
        head: tuple[StreamEventIR, ...] = (self.event,) if self.event is not None else ()
        return head + self.following


FinishReason = Literal["stop", "tool_calls", "length", "content_filter", "error"]

# 各协议的终态词 → 统一词汇。未知值原样保留，避免丢信息。
_FINISH_ALIASES: dict[str, str] = {
    "stop": "stop",
    "end_turn": "stop",
    "stop_sequence": "stop",
    "tool_calls": "tool_calls",
    "tool_use": "tool_calls",
    "function_call": "tool_calls",
    "length": "length",
    "max_tokens": "length",
    "content_filter": "content_filter",
    "refusal": "content_filter",
    "safety": "content_filter",
}


def canonical_finish(reason: str | None) -> str | None:
    """把各协议的 finish/stop reason 归一化成统一词汇（未知值原样返回）。"""
    if reason is None:
        return None
    return _FINISH_ALIASES.get(reason, reason)
