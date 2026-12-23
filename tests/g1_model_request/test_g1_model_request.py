"""g1_model_request：SSE 累积、响应解析、历史回放与请求编码。"""

from __future__ import annotations

import json
from collections.abc import Iterable

import pytest

from g0_core.harness_types.model_contract import (
    ModelCallError,
    Request,
    RequestConfig,
    Thinking,
)
from g0_core.harness_types.record import (
    Assistant,
    Failed,
    Final,
    Input,
    Reasoning,
    Record,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Call as ToolCall
from g0_core.harness_types.tool_contract import Kind, Parameters, Property, Result, Risk
from g1_model_request import sse
from g1_model_request.backend import BackendResponse
from g1_model_request.factory import factory
from g1_model_request.history_messages import append_history, build_tools
from g1_model_request.openai_model import OpenAiConfig, OpenAiModel
from g1_model_request.response_parser import parse_response
from g1_model_request.sse import read_sse


class CollectingSink:
    def __init__(self) -> None:
        self.deltas: list[tuple[str, object]] = []

    def __call__(self, delta: tuple[str, object]) -> None:
        self.deltas.append(delta)


# ---- SSE ----


def test_sse_text_and_reasoning_deltas() -> None:
    """SSE 文本与思维链增量按出现顺序进 sink；role/空行/注释不算增量。"""
    sink = CollectingSink()
    r = read_sse(
        [
            'data: {"choices":[{"delta":{"role":"assistant"}}]}',
            'data: {"choices":[{"delta":{"reasoning_content":"思考一"}}]}',
            "",
            'data: {"choices":[{"delta":{"content":"你"}}]}',
            ": keep-alive",
            'data: {"choices":[{"delta":{"content":"好","reasoning_content":"思考二"}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
            "data: [DONE]",
        ],
        sink,
    )
    assert r.text == "你好"
    assert r.reasoning == "思考一思考二"
    assert r.tool_calls == ()
    assert sink.deltas == [
        ("reasoning", "思考一"),
        ("text", "你"),
        ("text", "好"),
        ("reasoning", "思考二"),
    ]


def test_sse_tool_calls_join_by_index() -> None:
    """tool_calls 按 index 拼接 id/name/arguments 分片，空 arguments 补 {}。"""
    r = read_sse(
        [
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"rea","arguments":"{\\"fi"}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":1,"id":"c2","function":{"name":"g"}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"l","arguments":"le\\":1}"}}]}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
            "data: [DONE]",
        ]
    )
    assert len(r.tool_calls) == 2
    assert r.tool_calls[0] == ToolCall("c1", "real", '{"file":1}')
    assert r.tool_calls[1] == ToolCall("c2", "g", "{}")


def test_sse_sparse_index_single_call_compressed() -> None:
    """稀疏 index：非 0 基的单个调用（全空槽被压缩）仍正常产出，不产出空槽调用。"""
    r = read_sse(
        [
            'data: {"choices":[{"delta":{"tool_calls":[{"index":2,"id":"c9","function":{"name":"complete_task","arguments":"{\\\"rep"}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":2,"function":{"arguments":"ort\\\":\\\"ok\\\"}"}}]}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
            "data: [DONE]",
        ]
    )
    assert len(r.tool_calls) == 1
    assert r.tool_calls[0] == ToolCall("c9", "complete_task", '{"report":"ok"}')


def test_sse_same_index_multiple_calls_merge_into_bad_frame() -> None:
    """已知局限：多个调用共用同一 index 会拼进同一 builder，产出坏帧被拒为 Failed。

    记录现状而不是期望行为；要支持得按 id 分桶（见 sse.py finish 的注释）。
    """
    r = read_sse(
        [
            'data: {"choices":[{"delta":{"tool_calls":[{"index":2,"id":"a","function":{"name":"foo","arguments":"1"}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":2,"id":"b","function":{"name":"Bar","arguments":"2"}}]}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
            "data: [DONE]",
        ]
    )
    # 合并成一个调用：name 拼接、arguments 拼接。
    assert len(r.tool_calls) == 1
    assert r.tool_calls[0].name == "fooBar"
    assert r.tool_calls[0].arguments == "12"


def test_sse_usage_only_chunk_accumulated() -> None:
    """没有 choices 的纯 usage 收尾块也会被累积；后到的非空 usage 覆盖先前的。"""
    r = read_sse(
        [
            'data: {"choices":[{"delta":{"content":"hi"}}]}',
            'data: {"choices":[],"usage":{"total_tokens":7}}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
            "data: [DONE]",
        ]
    )
    assert r.text == "hi"
    assert r.usage is not None and r.usage.total_tokens == 7

    latest = read_sse(
        [
            'data: {"choices":[{"delta":{"content":"hi"}}],"usage":{"prompt_tokens":3,"completion_tokens":2,"total_tokens":5}}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":4,"total_tokens":14}}',
            "data: [DONE]",
        ]
    )
    assert latest.usage is not None
    assert (latest.usage.prompt_tokens, latest.usage.completion_tokens, latest.usage.total_tokens) == (10, 4, 14)
    none = read_sse(['data: {"choices":[{"delta":{"content":"hi"},"finish_reason":"stop"}]}', "data: [DONE]"])
    assert none.usage is None


def test_sse_incomplete_and_truncated() -> None:
    """缺 [DONE] 或缺 finish_reason → IncompleteStream；length → Truncated；非法终态 → Failed。"""
    with pytest.raises(ModelCallError) as exc:
        read_sse(['data: {"choices":[{"delta":{"content":"hi"},"finish_reason":"stop"}]}'])
    assert exc.value.kind == "IncompleteStream"
    with pytest.raises(ModelCallError) as exc:
        read_sse(['data: {"choices":[{"delta":{"content":"hi"}}]}', "data: [DONE]"])
    assert exc.value.kind == "IncompleteStream"
    with pytest.raises(ModelCallError) as exc:
        read_sse(['data: {"choices":[{"delta":{"content":"hi"},"finish_reason":"content_filter"}]}', "data: [DONE]"])
    assert exc.value.kind == "Failed"
    with pytest.raises(ModelCallError) as exc:
        read_sse(['data: {"choices":[{"delta":{"content":"hi"},"finish_reason":"length"}]}', "data: [DONE]"])
    assert exc.value.kind == "Truncated"


def test_sse_malformed_lines_raise_failed() -> None:
    """畸形 JSON、非对象 choices、负 index 等返回 Failed 而不是崩溃。"""
    for line in (
        "data: not json",
        'data: {"choices":["x"]}',
        'data: {"choices":[{"delta":[1]}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":-1}]}}]}',
    ):
        with pytest.raises(ModelCallError) as exc:
            read_sse([line])
        assert exc.value.kind == "Failed"
    with pytest.raises(ModelCallError) as exc:
        read_sse([""])
    assert exc.value.kind == "IncompleteStream"


def test_sse_error_frame_surfaces_upstream_message() -> None:
    """200 流里的 error 帧（无 choices）抛 Failed 并保留上游文案；普通收尾帧不受影响。"""
    with pytest.raises(ModelCallError) as exc:
        read_sse(['data: {"error": {"message": "unsupported reasoning_effort max for this model"}}'])
    assert exc.value.kind == "Failed"
    assert "unsupported reasoning_effort" in str(exc.value)
    with pytest.raises(ModelCallError) as exc:
        read_sse(['data: {"error": "boom"}'])
    assert exc.value.kind == "IncompleteStream"
    usage = read_sse(
        [
            'data: {"choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}',
            'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}',
            "data: [DONE]",
        ]
    )
    assert usage.usage is not None and usage.usage.total_tokens == 2


def test_sse_tool_calls_null_means_none() -> None:
    """tool_calls 显式为 null 视为无工具调用。"""
    r = read_sse(
        [
            'data: {"choices":[{"delta":{"content":"ok","tool_calls":null}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
            "data: [DONE]",
        ]
    )
    assert r.text == "ok" and r.tool_calls == ()


def test_sse_reasoning_fallback_field() -> None:
    """reasoning_content 为空时回退到 reasoning 字段。"""
    r = read_sse(
        [
            'data: {"choices":[{"delta":{"reasoning":"fallback","content":"x"}}]}',
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}',
            "data: [DONE]",
        ]
    )
    assert r.reasoning == "fallback"


def test_sse_bytes_split_across_chunks() -> None:
    """任意分片大小的字节流都能正确按行累积。"""
    acc = sse.Accumulator()
    pending: list[bytes] = []
    payload = b'data: {"choices":[{"delta":{"content":"hi"},"finish_reason":"stop"}]}\ndata: [DONE]\n'
    for index in range(0, len(payload), 7):
        sse.consume_bytes(acc, pending, payload[index : index + 7])
    assert acc.finish().text == "hi"


# ---- parse_response ----


def test_parse_response_plain_text() -> None:
    """非流式响应解析普通文本回答。"""
    r = parse_response('{"choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"hello"}}]}')
    assert r.text == "hello" and r.reasoning is None and r.tool_calls == ()


def test_parse_response_reasoning_precedence() -> None:
    """reasoning_content 优先，空字符串时回退 reasoning。"""
    r1 = parse_response('{"choices":[{"finish_reason":"stop","message":{"content":"hi","reasoning_content":"think"}}]}')
    assert r1.reasoning == "think"
    r2 = parse_response(
        '{"choices":[{"finish_reason":"stop","message":{"content":"hi","reasoning_content":"","reasoning":"fallback"}}]}'
    )
    assert r2.reasoning == "fallback"
    r3 = parse_response('{"choices":[{"finish_reason":"stop","message":{"content":"hi"}}]}')
    assert r3.reasoning is None


def test_parse_response_malformed_choices() -> None:
    """畸形 choices、空数组或非 JSON 返回 Failed。"""
    for body in ('{"choices":["not-an-object"]}', '{"choices":[null]}', '{"choices":[]}', "not json"):
        with pytest.raises(ModelCallError) as exc:
            parse_response(body)
        assert exc.value.kind == "Failed"


def test_parse_response_multiple_tool_calls() -> None:
    """解析多个 tool_calls 与 null content。"""
    r = parse_response(
        '{"choices":[{"finish_reason":"tool_calls","message":{"content":null,"tool_calls":'
        '[{"id":"c1","function":{"name":"f","arguments":"{}"}},{"id":"c2","function":{"name":"g","arguments":"{}"}}]}}]}'
    )
    assert r.text == "" and len(r.tool_calls) == 2
    assert r.tool_calls[0].id == "c1" and r.tool_calls[1].name == "g"


def test_parse_response_tool_calls_null() -> None:
    """message.tool_calls 为 null 视为无工具调用。"""
    r = parse_response('{"choices":[{"finish_reason":"stop","message":{"content":"hi","tool_calls":null}}]}')
    assert r.text == "hi" and r.tool_calls == ()


def test_parse_response_finish_reason_errors() -> None:
    """finish_reason 缺失/非法/length 分别映射 IncompleteStream/Failed/Truncated。"""
    with pytest.raises(ModelCallError) as exc:
        parse_response('{"choices":[{"message":{"content":"hi"}}]}')
    assert exc.value.kind == "IncompleteStream"
    with pytest.raises(ModelCallError) as exc:
        parse_response('{"choices":[{"finish_reason":"content_filter","message":{"content":"hi"}}]}')
    assert exc.value.kind == "Failed"
    with pytest.raises(ModelCallError) as exc:
        parse_response('{"choices":[{"finish_reason":"length","message":{"content":"hi"}}]}')
    assert exc.value.kind == "Truncated"


def test_parse_response_usage_and_zero_or_missing_is_none() -> None:
    """usage 解析 prompt/input 与 completion/output 别名；total 缺失时补齐，全零或缺失为 None。"""
    r = parse_response(
        '{"choices":[{"finish_reason":"stop","message":{"content":"hi"}}],"usage":{"prompt_tokens":12,"completion_tokens":4,"total_tokens":16}}'
    )
    assert r.usage is not None and (r.usage.prompt_tokens, r.usage.completion_tokens, r.usage.total_tokens) == (12, 4, 16)
    derived = parse_response(
        '{"choices":[{"finish_reason":"stop","message":{"content":"hi"}}],"usage":{"input_tokens":5,"output_tokens":2}}'
    )
    assert derived.usage is not None and derived.usage.total_tokens == 7
    zero = parse_response(
        '{"choices":[{"finish_reason":"stop","message":{"content":"hi"}}],"usage":{"prompt_tokens":0,"completion_tokens":0,"total_tokens":0}}'
    )
    assert zero.usage is None
    missing = parse_response('{"choices":[{"finish_reason":"stop","message":{"content":"hi"}}]}')
    assert missing.usage is None


# ---- history playback ----


def test_append_history_merges_content_and_tool_calls() -> None:
    """同一次 assistant 的 content 与多个 tool_calls 合并成一条消息，tool_result 作为 tool 消息。"""
    records = [
        Record(1, None, 1, Input("hi")),
        Record(2, 1, 1, Assistant("plan")),
        Record(3, 2, 1, ToolCallPart(ToolCall("c1", "f", "{}"))),
        Record(4, 3, 1, ToolCallPart(ToolCall("c2", "g", "{}"))),
        Record(5, 4, 1, ToolResultPart(Result("c1", "ok", False))),
    ]
    out: list[dict[str, object]] = []
    append_history(out, records)
    assert len(out) == 3
    assistant = out[1]
    assert assistant["role"] == "assistant" and assistant["content"] == "plan"
    assert len(assistant["tool_calls"]) == 2  # type: ignore[arg-type]
    assert out[2]["role"] == "tool"


def test_append_history_final_is_assistant() -> None:
    """final 记录按 assistant 角色回放。"""
    records = [Record(1, None, 1, Input("hi")), Record(2, 1, 1, Final("report"))]
    out: list[dict[str, object]] = []
    append_history(out, records)
    assert len(out) == 2
    assert out[1]["role"] == "assistant" and out[1]["content"] == "report"


def test_append_history_skips_reasoning_and_respects_summary() -> None:
    """reasoning 不回传；检查点之前的记录跳过，摘要放在最前。"""
    records = [
        Record(1, None, 1, Input("old")),
        Record(2, 1, 1, Assistant("old reply")),
        Record(3, 2, 1, Reasoning("hidden")),
        Record(4, 3, 1, Summary(2, "summary text")),
        Record(5, 4, 1, Input("new")),
    ]
    out: list[dict[str, object]] = []
    append_history(out, records)
    assert out[0] == {"role": "user", "content": "[context summary]\nsummary text"}
    assert out[1] == {"message": None, "role": "user", "content": "new"} or out[1] == {"role": "user", "content": "new"}
    assert all("hidden" not in str(m) for m in out)


def test_append_history_skips_turn_end_error() -> None:
    """turn_end（含失败错误文本）不进入模型上下文。"""
    records = [
        Record(1, None, 1, Input("hi")),
        Record(2, 1, 1, TurnEnd(Failed("Failed: upstream HTTP 400: secret error"))),
        Record(3, 2, 2, Input("next")),
    ]
    out: list[dict[str, object]] = []
    append_history(out, records)
    assert out == [{"role": "user", "content": "hi"}, {"role": "user", "content": "next"}]
    assert all("secret error" not in str(m) for m in out)


def test_build_tools_schema() -> None:
    """工具定义编码为 OpenAI function schema；空列表返回 None。"""
    class T:
        name = "read"
        description = "read a file"
        risk = Risk.READ
        parameters = Parameters(
            properties=(Property("path", Kind.STRING, "the path"),),
            required=("path",),
        )

    built = build_tools([T()])
    assert built is not None
    assert built[0]["type"] == "function"
    fn = built[0]["function"]
    assert fn["name"] == "read" and fn["parameters"]["required"] == ["path"]  # type: ignore[index]
    assert fn["parameters"]["properties"]["path"]["type"] == "string"  # type: ignore[index]
    assert build_tools([]) is None


def test_build_tools_schema_array_number_enum() -> None:
    """工具参数 schema 输出 array 的 items、number 类型与 string 的 enum。"""

    class T:
        name = "search"
        description = "d"
        risk = Risk.READ
        parameters = Parameters(
            properties=(
                Property("tags", Kind.ARRAY, "t", items=Kind.STRING),
                Property("ratio", Kind.NUMBER, "r"),
                Property("mode", Kind.STRING, "m", enum_values=("fast", "safe")),
            ),
            required=("tags",),
        )

    built = build_tools([T()])
    assert built is not None
    props = built[0]["function"]["parameters"]["properties"]  # type: ignore[index]
    assert props["tags"] == {"type": "array", "description": "t", "items": {"type": "string"}}
    assert props["ratio"]["type"] == "number"
    assert props["mode"]["enum"] == ["fast", "safe"]


# ---- Thinking ----


def test_thinking_parse_and_wire() -> None:
    """Thinking 枚举解析与 wire 取值：off 不发字段。"""
    assert Thinking.parse("ultra") is Thinking.ULTRA
    assert Thinking.parse("extreme") is None
    assert Thinking.OFF.wire() is None
    assert Thinking.XHIGH.wire() == "xhigh"


# ---- OpenAiModel against a fake backend ----


class FakeResponse:
    """测试用后端响应：固定状态、内容类型与字节体。"""

    def __init__(self, status: int, body: bytes, content_type: str = "text/event-stream") -> None:
        self.status = status
        self.body = body
        self.content_type = content_type

    def iter_bytes(self) -> Iterable[bytes]:
        return [self.body]


class FakeBackend:
    """测试用模型后端：记录请求体并返回固定响应。"""

    def __init__(self, response: FakeResponse) -> None:
        self.response = response
        self.calls: list[bytes] = []

    def complete(self, body: bytes) -> BackendResponse:
        self.calls.append(body)
        return self.response


def test_openai_model_sends_encoded_request_and_parses_sse() -> None:
    """OpenAiModel 编码请求（系统/提醒/历史/思考/max_tokens）经后端发送并解析 SSE。"""
    stream = (
        'data: {"choices":[{"delta":{"content":"hel"}}]}\n'
        'data: {"choices":[{"delta":{"content":"lo"}}]}\n'
        'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n'
        "data: [DONE]\n"
    ).encode()
    backend = FakeBackend(FakeResponse(200, stream))
    sink = CollectingSink()
    model = OpenAiModel(OpenAiConfig(model="default-model", backend=backend))
    response = model.request(
        Request(
            history=[Record(1, None, 1, Input("hi"))],
            system="be helpful",
            tools=(),
            reminder="remember",
            sink=sink,
            request_config=RequestConfig(model="m1", thinking=Thinking.HIGH, output_max=100),
        )
    )
    assert response.text == "hello"
    assert sink.deltas == [("text", "hel"), ("text", "lo")]
    payload = json.loads(backend.calls[0])
    assert payload["model"] == "m1" and payload["stream"] is True
    assert payload["reasoning_effort"] == "high" and payload["max_tokens"] == 100
    assert payload["messages"][0] == {"role": "system", "content": "be helpful\n\nremember"}
    assert payload["messages"][1] == {"role": "user", "content": "hi"}
    assert [message["role"] for message in payload["messages"]].count("system") == 1


def test_openai_model_merges_reminder_into_single_system_message() -> None:
    """运行时提醒与系统提示合并成一条 system 消息（reminder 单独时也只是一条）。"""
    backend = FakeBackend(FakeResponse(200, b'{"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]}', content_type="application/json"))
    model = OpenAiModel(OpenAiConfig(model="m", backend=backend))
    model.request(Request(history=[], system="", reminder="only reminder"))
    payload = json.loads(backend.calls[0])
    assert payload["messages"] == [{"role": "system", "content": "only reminder"}]


def test_openai_model_parses_plain_json_response() -> None:
    """后端返回 JSON（非 SSE）时解析并把全文发给 sink。"""
    body = b'{"choices":[{"finish_reason":"stop","message":{"content":"plain"}}]}'
    backend = FakeBackend(FakeResponse(200, body, content_type="application/json"))
    sink = CollectingSink()
    response = OpenAiModel(OpenAiConfig(model="m", backend=backend)).request(Request(history=(), sink=sink))
    assert response.text == "plain"
    assert sink.deltas == [("text", "plain")]


def test_openai_model_status_maps_to_error_kinds() -> None:
    """后端非 200 状态映射成 AuthenticationFailed / UpstreamUnavailable / Failed。"""
    for status, kind in ((401, "AuthenticationFailed"), (403, "AuthenticationFailed"), (429, "UpstreamUnavailable"), (500, "UpstreamUnavailable"), (400, "Failed")):
        backend = FakeBackend(FakeResponse(status, b"err", content_type="application/json"))
        with pytest.raises(ModelCallError) as exc:
            OpenAiModel(OpenAiConfig(model="m", backend=backend)).request(Request(history=()))
        assert exc.value.kind == kind


def test_factory_creates_session_with_request_config() -> None:
    """factory 按 turn 的 RequestConfig 创建会话，cancel/close 可用。"""
    backend = FakeBackend(FakeResponse(200, b"", content_type="text/event-stream"))
    f = factory(backend)
    session = f.create(RequestConfig(model="turn-model"))
    assert session.model is not None
    session.cancel()
    session.close()
