"""把原生 Harness 事件投影成冻结的 NDJSON 契约。

输出形状与 `ui/api/harness.ts` 的 ChatStreamEvent 对齐：text / reasoning /
final / response_start / response_reset / tool_start / tool_end / error / done。
这里只做映射与编码，不携带运行时策略。
"""

from __future__ import annotations

import json
from typing import Any

from g0_core.harness_types.record import (
    Cancelled,
    Completed,
    Failed,
    FinalMissing,
    MaxIters,
    StopReason,
)
from g2_harness_runtime.completion import COMPLETE_TASK_NAME

# 工具名 → 展示类别。真实名字始终保留在事件与历史的 name 字段里。
TOOL_KINDS: dict[str, str] = {
    COMPLETE_TASK_NAME: "completion",
    "read": "read",
    "grep": "search",
    "write": "edit",
    "bash": "execute",
}

_STOP_WIRE: dict[type[object], str] = {
    Completed: "end_turn",
    Cancelled: "cancelled",
    MaxIters: "max_turn_requests",
    FinalMissing: "final_missing",
    Failed: "failed",
}


def encode_event(value: dict[str, Any]) -> bytes:
    """把一个事件对象编码成一行 NDJSON（以换行结尾）。"""
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _is_goal_complete(arguments: str | None) -> bool:
    """goal 调用是否是完成动作（goal(action="finish", type="target") 也算 completion 类）。"""
    if not arguments:
        return False
    try:
        parsed = json.loads(arguments)
    except (ValueError, TypeError):
        return False
    return isinstance(parsed, dict) and parsed.get("action") == "finish" and parsed.get("type") == "target"


def tool_kind(name: str, arguments: str | None = None) -> str:
    """工具名 → 展示类别（未知工具归为 other；goal(action="finish", type="target") 归 completion）。"""
    if name == "goal" and _is_goal_complete(arguments):
        return "completion"
    return TOOL_KINDS.get(name, "other")


def preview_arg(arguments: str) -> str:
    """参数预览：截取前 120 个字符。"""
    return arguments[:120]


def stop_wire(reason: StopReason) -> str:
    """StopReason → NDJSON wire 词。done 帧与历史 turn_end 共用同一套词汇。"""
    return _STOP_WIRE[type(reason)]


def stop_error(reason: StopReason) -> str | None:
    """failed 之外的终态没有附带文案。"""
    if isinstance(reason, Failed):
        return reason.message
    return None


def text_event(kind: str, text: str, attempt_id: int) -> dict[str, Any]:
    """构造带尝试 id 的增量事件（text / reasoning / final）。"""
    return {"type": kind, "text": text, "attempt_id": attempt_id}


def response_start(attempt_id: int) -> dict[str, Any]:
    """构造 response_start 事件：新一次模型尝试开始。"""
    return {"type": "response_start", "attempt_id": attempt_id}


def response_reset(attempt_id: int) -> dict[str, Any]:
    """构造 response_reset 事件：该尝试的临时增量作废。"""
    return {"type": "response_reset", "attempt_id": attempt_id}


def tool_start(call_id: str, name: str, arguments: str) -> dict[str, Any]:
    """构造 tool_start 事件：模型发起一次工具调用。"""
    return {
        "type": "tool_start",
        "id": call_id,
        "name": name,
        "kind": tool_kind(name, arguments),
        "title": f"{name} {preview_arg(arguments)}",
        "input": arguments,
    }


def tool_end(call_id: str, failed: bool, output: str) -> dict[str, Any]:
    """构造 tool_end 事件：工具调用完成（failed → status failed）。"""
    return {"type": "tool_end", "id": call_id, "status": "failed" if failed else "completed", "output": output}


def error_event(message: str) -> dict[str, Any]:
    """构造 error 事件：turn 失败或出错时的可读消息。"""
    return {"type": "error", "message": message}


def done_event(stop_reason: str) -> dict[str, Any]:
    """构造 done 事件：turn 终态（end_turn / cancelled / failed / final_missing 等）。"""
    return {"type": "done", "stop_reason": stop_reason}
