"""OpenAI 兼容 SSE 增量累积与读取。

每一行 `data:` 都是一个完整 JSON：delta 可能只有 role、content 可能为 null、
tool_calls 按 index 分片。流完整性有硬校验：必须收到 `[DONE]` 且 `finish_reason`
是终态值，否则按 typed 瞬断错误返回。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal

from g0_core.harness_types.model_contract import DeltaSink, ModelCallError, Response
from g0_core.harness_types.tool_contract import Call as ToolCall

from .response_parser import check_terminal_reason


@dataclass(slots=True)
class _CallBuilder:
    """单个 tool_call 的分片累积器：id / name / arguments 都是分片。"""

    id: list[str] = field(default_factory=list)
    name: list[str] = field(default_factory=list)
    arguments: list[str] = field(default_factory=list)


def _load_chunk(data: str) -> dict[str, object]:
    try:
        root = json.loads(data)
    except ValueError as exc:
        raise ModelCallError("Failed") from exc
    match root:
        case dict() as obj:
            return obj
        case _:
            raise ModelCallError("Failed")


class Accumulator:
    """逐行消费 SSE 文本，累积出完整 Response；可选地把增量交给 sink。"""

    def __init__(self, sink: DeltaSink | None = None) -> None:
        self.sink = sink
        self._text: list[str] = []
        self._reasoning: list[str] = []
        self._calls: list[_CallBuilder] = []
        self._finish_reason: str | None = None
        self.done = False
        self.received = False

    def consume_line(self, raw_line: str) -> None:
        """消费一行 SSE 文本：空行与注释跳过，只处理 `data:` 行。"""
        line = raw_line.strip(" \t\r")
        match line:
            case "":
                return
            case _ if line.startswith(":"):
                return  # SSE 注释或心跳
            case _ if line.startswith("data:"):
                data = line[len("data:") :].strip(" \t")
                if data == "[DONE]":
                    self.done = True
                else:
                    self.consume_chunk(data)
            case _:
                return  # event: / id: / retry: 等忽略

    def consume_chunk(self, data: str) -> None:
        """消费一个 `data:` 的 JSON 块：累积内容、思维链与 tool_calls 分片。"""
        root = _load_chunk(data)
        match root.get("choices"):
            case None:
                return  # 只有 usage 的收尾块，没有 choices
            case list() as choices:
                match choices:
                    case []:
                        return
                    case [dict() as first, *_]:
                        choice_obj = first
                    case _:
                        raise ModelCallError("Failed")
            case _:
                raise ModelCallError("Failed")
        self.received = True

        reason = choice_obj.get("finish_reason")
        match reason:
            case str() as text:
                self._finish_reason = text
            case _:
                pass

        match choice_obj.get("delta"):
            case None:
                return
            case dict() as delta_obj:
                pass
            case _:
                raise ModelCallError("Failed")

        match delta_obj.get("content"):
            case str() as content if content:
                self._text.append(content)
                self._emit("text", content)
            case _:
                pass

        thought = delta_obj.get("reasoning_content")
        if not (isinstance(thought, str) and thought):
            thought = delta_obj.get("reasoning")
        match thought:
            case str() as reasoning if reasoning:
                self._reasoning.append(reasoning)
                self._emit("reasoning", reasoning)
            case _:
                pass

        match delta_obj.get("tool_calls"):
            case None:
                return
            case list() as calls:
                for item in calls:
                    self._consume_tool_call(item)
            case _:
                raise ModelCallError("Failed")

    def _consume_tool_call(self, item: object) -> None:
        match item:
            case dict() as item_obj:
                pass
            case _:
                raise ModelCallError("Failed")
        index_value = item_obj.get("index", 0)
        match index_value:
            case int() if not isinstance(index_value, bool) and index_value >= 0:
                index = index_value
            case _:
                raise ModelCallError("Failed")
        while len(self._calls) <= index:
            self._calls.append(_CallBuilder())
        builder = self._calls[index]
        match item_obj.get("id"):
            case str() as call_id:
                builder.id.append(call_id)
            case _:
                pass
        match item_obj.get("function"):
            case dict() as function:
                match function.get("name"):
                    case str() as name:
                        builder.name.append(name)
                    case _:
                        pass
                match function.get("arguments"):
                    case str() as arguments:
                        builder.arguments.append(arguments)
                    case _:
                        pass
            case _:
                pass

    def finish(self) -> Response:
        """流收尾校验并产出完整 Response；不完整或截断抛对应 typed 错误。"""
        if not self.done:
            raise ModelCallError("IncompleteStream")
        check_terminal_reason(self._finish_reason)
        if (self._finish_reason == "tool_calls") != (len(self._calls) != 0):
            raise ModelCallError("Failed")
        calls: list[ToolCall] = []
        for builder in self._calls:
            call_id = "".join(builder.id)
            name = "".join(builder.name)
            if not call_id or not name:
                raise ModelCallError("Failed")
            calls.append(ToolCall(call_id, name, "".join(builder.arguments) or "{}"))
        reasoning = "".join(self._reasoning) if self._reasoning else None
        return Response(text="".join(self._text), reasoning=reasoning, tool_calls=tuple(calls))

    def _emit(self, kind: Literal["text", "reasoning"], text: str) -> None:
        if self.sink is not None:
            self.sink((kind, text))


def read_sse(lines: list[str] | tuple[str, ...], sink: DeltaSink | None = None) -> Response:
    """把一组 SSE 文本行按顺序喂给 Accumulator 并产出 Response（测试与离线解析用）。"""
    accumulator = Accumulator(sink)
    for line in lines:
        accumulator.consume_line(line)
    return accumulator.finish()


def consume_bytes(accumulator: Accumulator, pending: list[bytes], chunk: bytes) -> None:
    """把网络分片按行喂给 Accumulator；跨分片的半行留在 pending 里。"""
    pending.append(chunk)
    data = b"".join(pending)
    pending.clear()
    while b"\n" in data:
        line, _, data = data.partition(b"\n")
        accumulator.consume_line(line.decode("utf-8", "replace"))
        if accumulator.done:
            return
    if data:
        pending.append(data)
