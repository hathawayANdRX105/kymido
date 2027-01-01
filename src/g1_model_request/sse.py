"""OpenAI 兼容 SSE 增量累积与读取。

每一行 `data:` 都是一个完整 JSON：delta 可能只有 role、content 可能为 null、
tool_calls 按 index 分片。流完整性有硬校验：必须收到 `[DONE]` 且 `finish_reason`
是终态值，否则按 typed 瞬断错误返回。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal

from g0_core.harness_types.model_contract import DeltaSink, ModelCallError, Response, Usage
from g0_core.harness_types.tool_contract import Call as ToolCall

from .response_parser import check_terminal_reason, parse_usage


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
    if isinstance(root, dict):
        return root
    raise ModelCallError("Failed")


class Accumulator:
    """逐行消费 SSE 文本，累积出完整 Response；可选地把增量交给 sink。"""

    def __init__(self, sink: DeltaSink | None = None) -> None:
        self.sink = sink
        self._text: list[str] = []
        self._reasoning: list[str] = []
        self._calls: list[_CallBuilder] = []
        self._finish_reason: str | None = None
        self._usage: Usage | None = None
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
        # usage 可能在只有 choices 的普通帧里，也可能在末尾只有 usage 的收尾帧里，
        # 所以要在 choices 提前返回之前读取；后到的非空值覆盖先前的。
        usage = parse_usage(root)
        if usage is not None:
            self._usage = usage
        if "choices" not in root:
            # 上游在 200 的 SSE 流里发错误帧（例如 {"error": {"message": ...}}）：
            # 把上游错误文案带出来，而不是在流结束时变成 IncompleteStream。
            error = root.get("error")
            if isinstance(error, dict):
                message = error.get("message")
                raise ModelCallError("Failed", message if isinstance(message, str) and message else "upstream error")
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
        if isinstance(reason, str):
            self._finish_reason = reason

        match choice_obj.get("delta"):
            case None:
                return
            case dict() as delta_obj:
                pass
            case _:
                raise ModelCallError("Failed")

        content = delta_obj.get("content")
        if isinstance(content, str) and content:
            self._text.append(content)
            self._emit("text", content)

        thought = delta_obj.get("reasoning_content")
        if not (isinstance(thought, str) and thought):
            thought = delta_obj.get("reasoning")
        if isinstance(thought, str) and thought:
            self._reasoning.append(thought)
            self._emit("reasoning", thought)

        match delta_obj.get("tool_calls"):
            case None:
                return
            case list() as calls:
                for item in calls:
                    self._consume_tool_call(item)
            case _:
                raise ModelCallError("Failed")

    def _consume_tool_call(self, item: object) -> None:
        if not isinstance(item, dict):
            raise ModelCallError("Failed")
        item_obj = item
        index_value = item_obj.get("index", 0)
        if isinstance(index_value, int) and not isinstance(index_value, bool) and index_value >= 0:
            index = index_value
        else:
            raise ModelCallError("Failed")
        while len(self._calls) <= index:
            self._calls.append(_CallBuilder())
        builder = self._calls[index]
        call_id = item_obj.get("id")
        if isinstance(call_id, str):
            builder.id.append(call_id)
        function = item_obj.get("function")
        if isinstance(function, dict):
            name = function.get("name")
            if isinstance(name, str):
                builder.name.append(name)
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                builder.arguments.append(arguments)

    def finish(self) -> Response:
        """流收尾校验并产出完整 Response；不完整或截断抛对应 typed 错误。"""
        if not self.done:
            raise ModelCallError("IncompleteStream")
        check_terminal_reason(self._finish_reason)
        # 稀疏 index 容错：部分上游（实测 minimax-m4 / deepseek-flash）的 tool_call
        # delta index 非 0 基（如 complete_task 固定 index=2），按 index 预建槽会留下
        # id/name/arguments 全空的槽位。提交前压缩掉全空槽，只保留真实调用；
        # 半空槽（有 id 没 name 之类）仍是坏帧，保持报错。
        # 已知局限：多个 tool_call 共用同一 index 时分片会拼进同一 builder（name
        # 拼成 "fooBar"、arguments 拼成非法 JSON），压缩救不了；按 id 分桶才有救，
        # 而上游没 id 的分片流（常见）本来就该报错，故保持现状。
        self._calls = [b for b in self._calls if b.id or b.name or b.arguments]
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
        return Response(
            text="".join(self._text),
            reasoning=reasoning,
            tool_calls=tuple(calls),
            usage=self._usage,
            finish_reason=self._finish_reason,
        )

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
