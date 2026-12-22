"""`Part` 与数据库 `kind`/`payload`/`tool_call_id` 列的编解码。

`tool_call_id` 单独存列，payload 里不重复；其他字段按 kind 编码成 JSON。
该模块不碰 SQL 连接，也不决定事务边界。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum

from g0_core.harness_types.record import (
    Assistant,
    Cancelled,
    Completed,
    Failed,
    Final,
    FinalMissing,
    Input,
    MaxIters,
    Part,
    Reasoning,
    StopReason,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
    stop_status,
)
from g0_core.harness_types.tool_contract import Call as ToolCall
from g0_core.harness_types.tool_contract import Result as ToolResult

from .errors import InvalidHistory


class PartKind(StrEnum):
    """`entries.kind` 列的取值。"""

    INPUT = "input"
    REASONING = "reasoning"
    ASSISTANT = "assistant"
    FINAL = "final"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    SUMMARY = "summary"
    TURN_END = "turn_end"


@dataclass(frozen=True, slots=True)
class EncodedPart:
    """一条 `Part` 的线上编码：kind 列、payload 列与 tool_call_id 列。"""

    kind: str
    payload: str
    tool_call_id: str | None = None


def _dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def encode_part(part: Part) -> EncodedPart:
    """把 `Part` 编码成 `entries` 行需要的三列。"""
    match part:
        case Input(text):
            return EncodedPart(PartKind.INPUT, _dumps({"text": text}))
        case Reasoning(text):
            return EncodedPart(PartKind.REASONING, _dumps({"text": text}))
        case Assistant(text):
            return EncodedPart(PartKind.ASSISTANT, _dumps({"text": text}))
        case Final(text):
            return EncodedPart(PartKind.FINAL, _dumps({"text": text}))
        case ToolCallPart(call):
            return EncodedPart(PartKind.TOOL_CALL, _dumps({"name": call.name, "arguments": call.arguments}), call.id)
        case ToolResultPart(result):
            return EncodedPart(PartKind.TOOL_RESULT, _dumps({"output": result.output, "failed": result.failed}), result.call_id)
        case Summary(until, text):
            return EncodedPart(PartKind.SUMMARY, _dumps({"until": until, "text": text}))
        case TurnEnd(reason):
            return EncodedPart(PartKind.TURN_END, _dumps({"status": _stop_status(reason), "err": _stop_error(reason)}))
    raise InvalidHistory(f"unknown part type: {type(part).__name__}")


def _stop_status(reason: StopReason) -> str:
    match reason:
        case Completed():
            return stop_status(reason)
        case Cancelled():
            return stop_status(reason)
        case MaxIters():
            return stop_status(reason)
        case FinalMissing():
            return stop_status(reason)
        case Failed(_):
            return stop_status(reason)
    raise AssertionError("unreachable")


def _stop_error(reason: StopReason) -> str | None:
    match reason:
        case Failed(message):
            return message
        case _:
            return None


def _loads(payload: str) -> dict[str, object]:
    try:
        value = json.loads(payload)
    except (ValueError, TypeError) as exc:
        raise InvalidHistory("invalid payload json") from exc
    match value:
        case dict():
            return value
        case _:
            raise InvalidHistory("payload must be an object")


def _text_field(payload: str, field: str = "text") -> str:
    value = _loads(payload).get(field)
    match value:
        case str():
            return value
        case _:
            raise InvalidHistory(f"missing text field: {field}")


def _int_field(data: dict[str, object], field: str) -> int:
    value = data.get(field)
    match value:
        case int() if not isinstance(value, bool):
            return value
        case _:
            raise InvalidHistory(f"invalid int field: {field}")


def _str_field(data: dict[str, object], field: str) -> str:
    value = data.get(field)
    match value:
        case str():
            return value
        case _:
            raise InvalidHistory(f"invalid str field: {field}")


def _decode_turn_end(data: dict[str, object]) -> StopReason:
    status = data.get("status")
    match status:
        case "completed":
            return Completed()
        case "cancelled":
            return Cancelled()
        case "max_iters":
            return MaxIters()
        case "final_missing":
            return FinalMissing()
        case "failed":
            return Failed(_str_field(data, "err"))
        case _:
            raise InvalidHistory(f"unknown turn_end status: {status!r}")


def decode_part(kind: str, payload: str, tool_call_id: str | None) -> Part:
    """把 `entries` 行的三列还原成 `Part`。"""
    match kind:
        case PartKind.INPUT:
            return Input(_text_field(payload))
        case PartKind.REASONING:
            return Reasoning(_text_field(payload))
        case PartKind.ASSISTANT:
            return Assistant(_text_field(payload))
        case PartKind.FINAL:
            return Final(_text_field(payload))
        case PartKind.TOOL_CALL:
            data = _loads(payload)
            if tool_call_id is None:
                raise InvalidHistory("missing tool_call_id")
            return ToolCallPart(ToolCall(tool_call_id, _str_field(data, "name"), _str_field(data, "arguments")))
        case PartKind.TOOL_RESULT:
            data = _loads(payload)
            if tool_call_id is None:
                raise InvalidHistory("missing tool_call_id")
            failed = data.get("failed", False)
            match failed:
                case bool():
                    return ToolResultPart(ToolResult(tool_call_id, _str_field(data, "output"), failed))
                case _:
                    raise InvalidHistory("invalid tool_result payload")
        case PartKind.SUMMARY:
            data = _loads(payload)
            return Summary(_int_field(data, "until"), _str_field(data, "text"))
        case PartKind.TURN_END:
            return TurnEnd(_decode_turn_end(_loads(payload)))
        case _:
            raise InvalidHistory(f"unknown kind: {kind}")
