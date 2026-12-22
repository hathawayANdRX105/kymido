"""g1_model_request.protocol：IR 两跳转换、各格式 codec 与流式事件。"""

from __future__ import annotations

import json

import pytest

from g1_model_request.protocol.ir import (
    MessageIR,
    Protocol,
    RequestIR,
    ResponseIR,
    Role,
    StreamEventIR,
    StreamKind,
    ToolCallIR,
    ToolSpecIR,
    UsageIR,
)
from g1_model_request.protocol.registry import (
    UnsupportedProtocol,
    codec_for,
    protocol_for_channel_type,
    protocol_for_path,
)


def loads(frame: bytes) -> dict:
    """取 SSE 帧里的 JSON（去掉 `data: ` 与空行）。"""
    text = frame.decode().strip()
    assert text.startswith("data: ")
    return json.loads(text[len("data: ") :])


# ---- registry ----


def test_protocol_for_path() -> None:
    """入站路径映射到协议：/v1/chat、/v1/messages、/v1/responses、/v1beta，其余 passthrough。"""
    assert protocol_for_path("/v1/chat/completions") is Protocol.CHAT
    assert protocol_for_path("/v1/messages") is Protocol.MESSAGES
    assert protocol_for_path("/v1/responses") is Protocol.RESPONSES
    assert protocol_for_path("/v1beta/models/gemini-2.5-pro:generateContent") is Protocol.GEMINI
    assert protocol_for_path("/v1/models") is Protocol.PASSTHROUGH
    assert protocol_for_path("/v1/chat/completions/extra") is Protocol.CHAT
    # token 计数子路径不是补全接口：原样转发，不能被前缀匹配成对话请求。
    assert protocol_for_path("/v1/messages/count_tokens") is Protocol.PASSTHROUGH
    assert protocol_for_path("/v1/responses/input_tokens") is Protocol.PASSTHROUGH


def test_protocol_for_channel_type() -> None:
    """渠道类型映射到上游协议：claude→messages、gemini→gemini、空→chat、未知→passthrough。"""
    assert protocol_for_channel_type("openai") is Protocol.CHAT
    assert protocol_for_channel_type("openai-responses") is Protocol.RESPONSES
    assert protocol_for_channel_type("claude") is Protocol.MESSAGES
    assert protocol_for_channel_type(" Anthropic ") is Protocol.MESSAGES
    assert protocol_for_channel_type("google") is Protocol.GEMINI
    assert protocol_for_channel_type("") is Protocol.CHAT
    assert protocol_for_channel_type("weird") is Protocol.PASSTHROUGH


def test_codec_for_every_protocol_and_unknown() -> None:
    """每种已知协议都有 codec；未知协议名仍抛 UnsupportedProtocol。"""
    for protocol in Protocol:
        assert codec_for(protocol).protocol is protocol
    with pytest.raises(UnsupportedProtocol):
        codec_for("future")  # type: ignore[arg-type]


# ---- chat ----


def test_chat_decode_request_shapes() -> None:
    """chat 请求：system 抽出、tool_calls / tool_result 映射、tools 与参数、未知字段进 extra。"""
    body = json.dumps(
        {
            "model": "gpt-x",
            "stream": True,
            "max_tokens": 100,
            "temperature": 0.5,
            "top_p": 0.9,
            "messages": [
                {"role": "system", "content": "be helpful"},
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "plan", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read", "arguments": '{"path":"a"}'}}]},
                {"role": "tool", "tool_call_id": "c1", "content": "file body"},
            ],
            "tools": [{"type": "function", "function": {"name": "read", "description": "read a file", "parameters": {"type": "object"}}}],
        }
    ).encode()
    ir = codec_for(Protocol.CHAT).decode_request(body)
    assert ir.model == "gpt-x" and ir.system == "be helpful"
    assert ir.stream and ir.max_tokens == 100 and ir.temperature == 0.5
    assert [m.role for m in ir.messages] == [Role.USER, Role.ASSISTANT, Role.TOOL]
    assert ir.messages[1].tool_calls == (ToolCallIR("c1", "read", '{"path":"a"}'),)
    assert ir.messages[2].tool_call_id == "c1"
    assert ir.tools == (ToolSpecIR("read", "read a file", {"type": "object"}),)
    assert ir.extra == {"top_p": 0.9}


def test_chat_decode_content_parts_and_errors() -> None:
    """content 支持 [{type:text}] 分片；缺 model 或非法 messages 报错。"""
    codec = codec_for(Protocol.CHAT)
    body = json.dumps({"model": "m", "messages": [{"role": "user", "content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}]}).encode()
    assert codec.decode_request(body).messages[0].content == "ab"
    with pytest.raises(ValueError):
        codec.decode_request(json.dumps({"messages": []}).encode())
    with pytest.raises(ValueError):
        codec.decode_request(json.dumps({"model": "m", "messages": [{"role": "bogus", "content": "x"}]}).encode())
    with pytest.raises(ValueError):
        codec.decode_request(b"not json")


def test_chat_encode_request_roundtrip() -> None:
    """IR → chat 请求 → IR 往返：system、工具调用与工具结果都保留。"""
    codec = codec_for(Protocol.CHAT)
    ir = RequestIR(
        model="m",
        system="sys",
        messages=(
            MessageIR(Role.USER, "hi"),
            MessageIR(Role.ASSISTANT, "plan", tool_calls=(ToolCallIR("c1", "read", "{}"),)),
            MessageIR(Role.TOOL, "result", tool_call_id="c1"),
        ),
        tools=(ToolSpecIR("read", "d", {"type": "object"}),),
        max_tokens=10,
        temperature=0.2,
        stream=True,
    )
    back = codec.decode_request(codec.encode_request(ir))
    assert back.model == "m" and back.system == "sys"
    assert [m.role for m in back.messages] == [Role.USER, Role.ASSISTANT, Role.TOOL]
    assert back.messages[1].tool_calls[0].name == "read"
    assert back.tools[0].name == "read"
    assert back.max_tokens == 10 and back.temperature == 0.2 and back.stream


def test_chat_response_roundtrip_and_usage() -> None:
    """chat 响应解码出正文/思维链/工具调用/终态/用量，再编码可还原。"""
    codec = codec_for(Protocol.CHAT)
    body = json.dumps(
        {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": "hi",
                        "reasoning_content": "think",
                        "tool_calls": [{"id": "c1", "function": {"name": "read", "arguments": "{}"}}],
                    },
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
        }
    ).encode()
    ir = codec.decode_response(body)
    assert ir.text == "hi" and ir.reasoning == "think"
    assert ir.tool_calls == (ToolCallIR("c1", "read", "{}"),)
    assert ir.finish_reason == "tool_calls"
    assert ir.usage == UsageIR(5, 3, 0, 8)
    again = codec.decode_response(codec.encode_response(ir))
    assert again.text == ir.text and again.tool_calls == ir.tool_calls


def test_chat_stream_decode_and_encode() -> None:
    """chat 流：文本/思维链/工具分片解码成 IR；编码器累积工具调用并在 finish 后补 [DONE]。"""
    codec = codec_for(Protocol.CHAT)
    line = b'data: {"choices":[{"delta":{"content":"hel"}}]}'
    decoded = codec.decode_stream_line(line)
    assert decoded.event is not None and decoded.event.kind is StreamKind.TEXT and decoded.event.text == "hel"

    thought = codec.decode_stream_line(b'data: {"choices":[{"delta":{"reasoning_content":"why"}}]}')
    assert thought.event is not None and thought.event.kind is StreamKind.REASONING

    call = codec.decode_stream_line(b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"read","arguments":"{\\"p"}}]}}]}')
    assert call.event is not None and call.event.kind is StreamKind.TOOL_CALL
    assert call.event.tool_call == ToolCallIR("c1", "read", '{"p')

    finish = codec.decode_stream_line(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}')
    assert finish.event is not None and finish.event.kind is StreamKind.FINISH and finish.event.finish_reason == "stop"
    assert codec.decode_stream_line(b"data: [DONE]").done
    assert codec.decode_stream_line(b": keep-alive").event is None
    assert codec.decode_stream_line(b"").event is None

    encoder = codec.new_stream_encoder()
    text_frame = loads(encoder.encode(StreamEventIR(StreamKind.TEXT, text="hi")))
    assert text_frame["choices"][0]["delta"]["content"] == "hi"
    encoder.encode(StreamEventIR(StreamKind.TOOL_CALL, tool_call=ToolCallIR("c1", "read", "{}"), index=0))
    encoder.encode(StreamEventIR(StreamKind.TOOL_CALL, tool_call=ToolCallIR("", "", '{"a":1}'), index=0))
    finish_frame = loads(encoder.encode(StreamEventIR(StreamKind.FINISH, finish_reason="tool_calls")))
    assert finish_frame["choices"][0]["finish_reason"] == "tool_calls"
    assert encoder.finish() == b"data: [DONE]\n\n"


# ---- messages ----


def test_messages_decode_request_shapes() -> None:
    """messages 请求：system 顶层、tool_result 映射为 tool 消息、text+tool_use 合并、input_schema。"""
    body = json.dumps(
        {
            "model": "claude-x",
            "max_tokens": 64,
            "system": "be brief",
            "stream": True,
            "messages": [
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": [{"type": "text", "text": "plan"}, {"type": "tool_use", "id": "t1", "name": "read", "input": {"path": "a"}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "body"}]},
            ],
            "tools": [{"name": "read", "description": "d", "input_schema": {"type": "object"}}],
        }
    ).encode()
    ir = codec_for(Protocol.MESSAGES).decode_request(body)
    assert ir.model == "claude-x" and ir.system == "be brief" and ir.max_tokens == 64 and ir.stream
    assert [m.role for m in ir.messages] == [Role.USER, Role.ASSISTANT, Role.TOOL]
    assert ir.messages[1].content == "plan"
    assert ir.messages[1].tool_calls == (ToolCallIR("t1", "read", '{"path":"a"}'),)
    assert ir.messages[2].tool_call_id == "t1" and ir.messages[2].content == "body"
    assert ir.tools == (ToolSpecIR("read", "d", {"type": "object"}),)


def test_messages_encode_request() -> None:
    """IR → messages 请求：system 顶层、连续 tool 结果合并进同一 user 消息、max_tokens 有默认值。"""
    ir = RequestIR(
        model="m",
        system="sys",
        messages=(
            MessageIR(Role.USER, "hi"),
            MessageIR(Role.ASSISTANT, "", tool_calls=(ToolCallIR("t1", "read", '{"a":1}'),)),
            MessageIR(Role.TOOL, "r1", tool_call_id="t1"),
            MessageIR(Role.TOOL, "r2", tool_call_id="t2"),
        ),
        stream=True,
    )
    body = json.loads(codec_for(Protocol.MESSAGES).encode_request(ir))
    assert body["system"] == "sys" and body["max_tokens"] == 4096 and body["stream"]
    assert body["messages"][1]["content"][0] == {"type": "tool_use", "id": "t1", "name": "read", "input": {"a": 1}}
    assert [block["tool_use_id"] for block in body["messages"][2]["content"]] == ["t1", "t2"]


def test_messages_response_roundtrip() -> None:
    """messages 响应解码出正文/工具/用量/终态，再编码回 messages。"""
    codec = codec_for(Protocol.MESSAGES)
    body = json.dumps(
        {
            "content": [{"type": "text", "text": "hi"}, {"type": "tool_use", "id": "t1", "name": "read", "input": {}}],
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 7, "output_tokens": 2},
        }
    ).encode()
    ir = codec.decode_response(body)
    assert ir.text == "hi" and ir.tool_calls == (ToolCallIR("t1", "read", "{}"),)
    assert ir.usage == UsageIR(7, 2, 0, 9) and ir.finish_reason == "tool_calls"  # 归一化成统一词汇
    again = codec.decode_response(codec.encode_response(ir))
    assert again.text == "hi" and again.tool_calls == ir.tool_calls
    assert json.loads(codec.encode_response(ResponseIR(text="done")))["stop_reason"] == "end_turn"


def test_messages_stream_decode_and_encode() -> None:
    """messages 流：text_delta / input_json_delta / message_delta / message_stop 解码与编码。"""
    codec = codec_for(Protocol.MESSAGES)
    text = codec.decode_stream_line(b'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hi"}}')
    assert text.event is not None and text.event.kind is StreamKind.TEXT and text.event.text == "hi"
    partial = codec.decode_stream_line(b'data: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"a\\""}}')
    assert partial.event is not None and partial.event.kind is StreamKind.TOOL_CALL and partial.event.tool_call == ToolCallIR("", "", '{"a"')
    stop = codec.decode_stream_line(b'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"}}')
    assert stop.event is not None and stop.event.kind is StreamKind.FINISH
    assert codec.decode_stream_line(b'data: {"type":"message_stop"}').done
    assert codec.decode_stream_line(b"event: ping").event is None

    encoder = codec.new_stream_encoder()
    start = encoder.encode(StreamEventIR(StreamKind.TEXT, text="hi"))
    assert b"event: message_start" in start and b"text_delta" in start
    call = encoder.encode(StreamEventIR(StreamKind.TOOL_CALL, tool_call=ToolCallIR("t1", "read", '{"a":1}')))
    assert b"tool_use" in call and b"input_json_delta" in call
    finish = encoder.encode(StreamEventIR(StreamKind.FINISH, finish_reason="tool_calls"))
    assert b"content_block_stop" in finish
    assert b"message_stop" in encoder.finish()


# ---- gemini ----


def test_gemini_decode_request_shapes() -> None:
    """gemini 请求：systemInstruction 抽出、contents 角色映射、functionCall/functionResponse、tools 展平。"""
    codec = codec_for(Protocol.GEMINI)
    body = json.dumps(
        {
            "systemInstruction": {"parts": [{"text": "be brief"}]},
            "contents": [
                {"role": "user", "parts": [{"text": "hi"}]},
                {"role": "model", "parts": [{"text": "plan"}, {"functionCall": {"name": "read", "args": {"path": "a"}}}]},
                {"role": "user", "parts": [{"functionResponse": {"name": "read", "response": {"content": "file body"}}}]},
            ],
            "tools": [{"functionDeclarations": [{"name": "read", "description": "d", "parameters": {"type": "object"}}]}],
            "generationConfig": {"temperature": 0.5, "maxOutputTokens": 128, "topP": 0.9},
        }
    ).encode()
    ir = codec.decode_request(body)
    assert ir.model == "" and ir.system == "be brief"
    assert [m.role for m in ir.messages] == [Role.USER, Role.ASSISTANT, Role.TOOL]
    assert ir.messages[1].tool_calls == (ToolCallIR("gemini_call_read", "read", '{"path":"a"}'),)
    assert ir.messages[2].tool_call_id == "gemini_call_read" and ir.messages[2].content == "file body"
    assert ir.tools == (ToolSpecIR("read", "d", {"type": "object"}),)
    assert ir.temperature == 0.5 and ir.max_tokens == 128
    assert ir.extra == {"generationConfig": {"topP": 0.9}}
    with pytest.raises(ValueError):
        codec.decode_request(b"not json")
    with pytest.raises(ValueError):
        codec.decode_request(b'{"contents": 1}')


def test_gemini_encode_request_roundtrip() -> None:
    """IR → gemini 请求 → IR：systemInstruction、functionCall、functionResponse 与 tools 保持，体内不带 model。"""
    codec = codec_for(Protocol.GEMINI)
    ir = RequestIR(
        model="ignored",
        system="sys",
        messages=(
            MessageIR(Role.USER, "hi"),
            MessageIR(Role.ASSISTANT, "plan", tool_calls=(ToolCallIR("c1", "read", '{"p":1}'),)),
            MessageIR(Role.TOOL, "out", tool_call_id="c1"),
        ),
        tools=(ToolSpecIR("read", "d", {"type": "object"}),),
        max_tokens=64,
        temperature=0.2,
    )
    wire = json.loads(codec.encode_request(ir))
    assert "model" not in wire
    assert wire["systemInstruction"] == {"parts": [{"text": "sys"}]}
    assert wire["tools"][0]["functionDeclarations"][0]["name"] == "read"
    assert wire["generationConfig"] == {"maxOutputTokens": 64, "temperature": 0.2}
    assert wire["contents"][1]["parts"][1] == {"functionCall": {"name": "read", "args": {"p": 1}}}
    back = codec.decode_request(codec.encode_request(ir))
    assert back.system == "sys"
    assert [m.role for m in back.messages] == [Role.USER, Role.ASSISTANT, Role.TOOL]
    assert back.messages[1].tool_calls[0].name == "read"
    assert back.messages[2].content == "out"
    assert back.tools == ir.tools and back.max_tokens == 64 and back.temperature == 0.2


def test_gemini_response_roundtrip() -> None:
    """gemini 响应解码出正文/思维链/工具调用/用量/终态（大写枚举归一化），再编码可还原。"""
    codec = codec_for(Protocol.GEMINI)
    body = json.dumps(
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {"text": "think", "thought": True},
                            {"text": "hi"},
                            {"functionCall": {"name": "read", "args": {"a": 1}}},
                        ],
                    },
                    "finishReason": "MAX_TOKENS",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 5,
                "candidatesTokenCount": 3,
                "thoughtsTokenCount": 2,
                "totalTokenCount": 10,
                "cachedContentTokenCount": 1,
            },
        }
    ).encode()
    ir = codec.decode_response(body)
    assert ir.text == "hi" and ir.reasoning == "think"
    assert ir.tool_calls == (ToolCallIR("gemini_call_read", "read", '{"a":1}'),)
    assert ir.finish_reason == "length"
    assert ir.usage == UsageIR(5, 5, 1, 10)
    again = codec.decode_response(codec.encode_response(ir))
    assert again.text == "hi" and again.reasoning == "think" and again.tool_calls == ir.tool_calls
    assert again.finish_reason == "length" and again.usage == ir.usage
    assert json.loads(codec.encode_response(ResponseIR(text="done")))["candidates"][0]["finishReason"] == "STOP"
    with pytest.raises(ValueError):
        codec.decode_response(b"{}")


def test_gemini_stream_decode_and_encode() -> None:
    """gemini 流：文本/思维链/functionCall/finishReason 解码，编码器累积参数并补发收尾帧。"""
    codec = codec_for(Protocol.GEMINI)
    text = codec.decode_stream_line(b'data: {"candidates":[{"content":{"parts":[{"text":"hel"}]}}]}')
    assert text.event is not None and text.event.kind is StreamKind.TEXT and text.event.text == "hel"
    thought = codec.decode_stream_line(b'data: {"candidates":[{"content":{"parts":[{"text":"why","thought":true}]}}]}')
    assert thought.event is not None and thought.event.kind is StreamKind.REASONING
    call = codec.decode_stream_line(
        b'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"read","args":{"p":1}}}]}}]}'
    )
    assert call.event is not None and call.event.kind is StreamKind.TOOL_CALL
    assert call.event.tool_call == ToolCallIR("gemini_call_read", "read", '{"p":1}')
    finish = codec.decode_stream_line(b'data: {"candidates":[{"content":{"parts":[]},"finishReason":"STOP"}]}')
    assert finish.event is not None and finish.event.kind is StreamKind.FINISH and finish.event.finish_reason == "stop"
    assert codec.decode_stream_line(b"data: [DONE]").done
    assert codec.decode_stream_line(b": keep-alive").event is None

    encoder = codec.new_stream_encoder()
    first = loads(encoder.encode(StreamEventIR(StreamKind.TEXT, text="hi")))
    assert first["candidates"][0]["content"]["parts"][0] == {"text": "hi"}
    assert encoder.encode(StreamEventIR(StreamKind.TOOL_CALL, index=0, tool_call=ToolCallIR("c1", "read", '{"p"'))) == b""
    frame = loads(encoder.encode(StreamEventIR(StreamKind.TOOL_CALL, index=0, tool_call=ToolCallIR("", "", ":1}"))))
    assert frame["candidates"][0]["content"]["parts"][0] == {"functionCall": {"name": "read", "args": {"p": 1}}}
    finish_frame = loads(encoder.encode(StreamEventIR(StreamKind.FINISH, finish_reason="tool_calls")))
    assert finish_frame["candidates"][0]["finishReason"] == "STOP"
    assert encoder.finish() == b""
    assert b"STOP" in codec.new_stream_encoder().finish()


def test_gemini_stream_chunk_yields_multiple_events() -> None:
    """同一个 Gemini chunk 里的文本 + finishReason + usageMetadata 按顺序产出全部事件。"""
    codec = codec_for(Protocol.GEMINI)
    line = (
        b'data: {"candidates":[{"content":{"parts":[{"text":"done"}]},"finishReason":"STOP"}],'
        b'"usageMetadata":{"promptTokenCount":1,"candidatesTokenCount":1}}'
    )
    decoded = codec.decode_stream_line(line)
    events = decoded.events()
    assert [event.kind for event in events] == [StreamKind.TEXT, StreamKind.FINISH, StreamKind.USAGE]
    assert events[0].text == "done" and events[1].finish_reason == "stop"
    assert events[2].usage == UsageIR(1, 1, 0, 2)
    assert decoded.event is events[0] and decoded.following == tuple(events[1:])

    call_line = b'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"read","args":{}}}]},"finishReason":"STOP"}]}'
    call_events = codec.decode_stream_line(call_line).events()
    assert [event.kind for event in call_events] == [StreamKind.TOOL_CALL, StreamKind.FINISH]
    assert call_events[1].finish_reason == "tool_calls"


def test_gemini_encode_drops_foreign_fields_and_maps_sampling() -> None:
    """跨协议转码时，其他协议的字段不原样带进 Gemini 请求：采样参数映射到 generationConfig，未知顶层字段丢弃。"""
    codec = codec_for(Protocol.GEMINI)
    ir = RequestIR(
        model="m",
        messages=(MessageIR(Role.USER, "hi"),),
        extra={
            "top_p": 0.9,
            "seed": 7,
            "stream_options": {"include_usage": True},
            "reasoning_effort": "max",
            "safetySettings": [{"category": "x"}],
        },
    )
    wire = json.loads(codec.encode_request(ir))
    assert wire["generationConfig"] == {"topP": 0.9, "seed": 7}
    assert "stream_options" not in wire and "reasoning_effort" not in wire
    assert wire["safetySettings"] == [{"category": "x"}]


def test_two_hop_chat_request_to_gemini_and_back() -> None:
    """chat 请求 → IR → gemini 请求；gemini 响应 → IR → chat 响应。"""
    chat = codec_for(Protocol.CHAT)
    gemini = codec_for(Protocol.GEMINI)
    body = json.dumps(
        {
            "model": "gpt-x",
            "max_tokens": 32,
            "messages": [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "function": {"name": "read", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c1", "content": "out"},
            ],
            "tools": [{"type": "function", "function": {"name": "read", "parameters": {"type": "object"}}}],
        }
    ).encode()
    converted = json.loads(gemini.encode_request(chat.decode_request(body)))
    assert converted["systemInstruction"] == {"parts": [{"text": "sys"}]}
    assert converted["contents"][0] == {"role": "user", "parts": [{"text": "hi"}]}
    assert converted["contents"][1]["role"] == "model"
    assert converted["contents"][1]["parts"][0]["functionCall"]["name"] == "read"
    assert converted["contents"][2]["role"] == "user"
    assert converted["contents"][2]["parts"][0]["functionResponse"]["name"] == "read"
    assert converted["generationConfig"]["maxOutputTokens"] == 32

    response = json.dumps({"candidates": [{"content": {"parts": [{"text": "done"}]}, "finishReason": "STOP"}]}).encode()
    chat_response = json.loads(chat.encode_response(gemini.decode_response(response)))
    assert chat_response["choices"][0]["message"]["content"] == "done"
    assert chat_response["choices"][0]["finish_reason"] == "stop"

    call_response = json.dumps(
        {"candidates": [{"content": {"parts": [{"functionCall": {"name": "read", "args": {"a": 1}}}]}, "finishReason": "STOP"}]}
    ).encode()
    call_ir = gemini.decode_response(call_response)
    assert call_ir.finish_reason == "tool_calls"
    converted_call = json.loads(chat.encode_response(call_ir))
    assert converted_call["choices"][0]["finish_reason"] == "tool_calls"
    assert converted_call["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "read"
    assert converted_call["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] == '{"a":1}'


# ---- passthrough ----


def test_passthrough_is_identity() -> None:
    """passthrough 请求/响应字节原样往返。"""
    codec = codec_for(Protocol.PASSTHROUGH)
    body = b'{"anything": true}'
    assert codec.encode_request(codec.decode_request(body)) == body
    assert codec.encode_response(codec.decode_response(body)) == body


# ---- 两跳 ----


def test_two_hop_chat_request_to_messages() -> None:
    """chat 请求 → IR → messages 请求：system、工具定义与工具结果跨协议保持。"""
    chat = codec_for(Protocol.CHAT)
    messages = codec_for(Protocol.MESSAGES)
    body = json.dumps(
        {
            "model": "m",
            "messages": [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "function": {"name": "read", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c1", "content": "out"},
            ],
            "tools": [{"type": "function", "function": {"name": "read", "parameters": {"type": "object"}}}],
        }
    ).encode()
    ir = chat.decode_request(body)
    converted = json.loads(messages.encode_request(ir))
    assert converted["system"] == "sys"
    assert converted["tools"] == [{"name": "read", "description": "", "input_schema": {"type": "object"}}]
    assert converted["messages"][1]["content"][0]["type"] == "tool_use"
    assert converted["messages"][2]["content"][0] == {"type": "tool_result", "tool_use_id": "c1", "content": "out"}


def test_two_hop_messages_response_to_chat() -> None:
    """messages 响应 → IR → chat 响应：文本与工具调用保持，终态映射。"""
    messages = codec_for(Protocol.MESSAGES)
    chat = codec_for(Protocol.CHAT)
    body = json.dumps(
        {"content": [{"type": "text", "text": "done"}, {"type": "tool_use", "id": "t1", "name": "read", "input": {"a": 1}}], "stop_reason": "tool_use"}
    ).encode()
    ir = messages.decode_response(body)
    converted = json.loads(chat.encode_response(ir))
    choice = converted["choices"][0]
    assert choice["message"]["content"] == "done"
    assert choice["message"]["tool_calls"][0]["function"]["arguments"] == '{"a":1}'
    assert choice["finish_reason"] == "tool_calls"


# ---- responses ----


def test_responses_decode_request_shapes() -> None:
    """responses 请求：instructions 抽出、input 支持字符串/消息/function_call/function_call_output、工具定义扁平。"""
    codec = codec_for(Protocol.RESPONSES)
    body = json.dumps(
        {
            "model": "gpt-5",
            "instructions": "be brief",
            "stream": True,
            "max_output_tokens": 128,
            "temperature": 0.3,
            "store": False,
            "input": [
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": [{"type": "output_text", "text": "plan"}]},
                {"type": "function_call", "call_id": "c1", "name": "read", "arguments": '{"path":"a"}'},
                {"type": "function_call_output", "call_id": "c1", "output": "file body"},
            ],
            "tools": [{"type": "function", "name": "read", "description": "d", "parameters": {"type": "object"}}],
        }
    ).encode()
    ir = codec.decode_request(body)
    assert ir.model == "gpt-5" and ir.system == "be brief" and ir.stream
    assert ir.max_tokens == 128 and ir.temperature == 0.3 and ir.extra == {"store": False}
    assert [m.role for m in ir.messages] == [Role.USER, Role.ASSISTANT, Role.ASSISTANT, Role.TOOL]
    assert ir.messages[2].tool_calls == (ToolCallIR("c1", "read", '{"path":"a"}'),)
    assert ir.messages[3].tool_call_id == "c1" and ir.messages[3].content == "file body"
    assert ir.tools == (ToolSpecIR("read", "d", {"type": "object"}),)

    plain = codec.decode_request(json.dumps({"model": "m", "input": "hello"}).encode())
    assert plain.messages == (MessageIR(Role.USER, "hello"),)


def test_responses_encode_request_roundtrip() -> None:
    """IR → responses 请求 → IR：instructions、扁平工具、function_call 与 function_call_output 保持。"""
    codec = codec_for(Protocol.RESPONSES)
    ir = RequestIR(
        model="m",
        system="sys",
        messages=(
            MessageIR(Role.USER, "hi"),
            MessageIR(Role.ASSISTANT, "plan", tool_calls=(ToolCallIR("c1", "read", '{"p":1}'),)),
            MessageIR(Role.TOOL, "out", tool_call_id="c1"),
        ),
        tools=(ToolSpecIR("read", "d", {"type": "object"}),),
        max_tokens=64,
        temperature=0.2,
        stream=True,
    )
    wire = json.loads(codec.encode_request(ir))
    assert wire["instructions"] == "sys" and wire["max_output_tokens"] == 64 and wire["stream"]
    assert wire["tools"] == [{"type": "function", "name": "read", "description": "d", "parameters": {"type": "object"}}]
    assert [item["type"] for item in wire["input"]] == ["message", "message", "function_call", "function_call_output"]
    assert wire["input"][1]["content"] == [{"type": "output_text", "text": "plan"}]
    assert wire["input"][2] == {"type": "function_call", "call_id": "c1", "name": "read", "arguments": '{"p":1}'}
    assert wire["input"][3] == {"type": "function_call_output", "call_id": "c1", "output": "out"}
    back = codec.decode_request(codec.encode_request(ir))
    assert back.system == "sys"
    assert [m.role for m in back.messages] == [Role.USER, Role.ASSISTANT, Role.ASSISTANT, Role.TOOL]


def test_responses_response_roundtrip() -> None:
    """responses 响应解码出正文/思维链/工具调用/用量/终态，再编码可还原。"""
    codec = codec_for(Protocol.RESPONSES)
    body = json.dumps(
        {
            "id": "resp_1",
            "status": "completed",
            "output": [
                {"type": "reasoning", "summary": [{"type": "summary_text", "text": "think"}]},
                {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "hi"}]},
                {"type": "function_call", "call_id": "c1", "name": "read", "arguments": "{}"},
            ],
            "usage": {"input_tokens": 5, "output_tokens": 3, "total_tokens": 8, "input_tokens_details": {"cached_tokens": 2}},
        }
    ).encode()
    ir = codec.decode_response(body)
    assert ir.text == "hi" and ir.reasoning == "think"
    assert ir.tool_calls == (ToolCallIR("c1", "read", "{}"),)
    assert ir.usage == UsageIR(5, 3, 2, 8)
    assert ir.finish_reason == "tool_calls"
    again = codec.decode_response(codec.encode_response(ir))
    assert again.text == "hi" and again.reasoning == "think" and again.tool_calls == ir.tool_calls
    assert codec.decode_response(codec.encode_response(ResponseIR(text="done", finish_reason="length"))).finish_reason == "length"


def test_responses_stream_decode_and_encode() -> None:
    """responses 流：文本/工具分片/完成事件解码，编码器补出生命周期事件与终态快照。"""
    codec = codec_for(Protocol.RESPONSES)
    text = codec.decode_stream_line(
        b'data: {"type":"response.output_text.delta","delta":"hel","output_index":0}'
    )
    assert text.event is not None and text.event.kind is StreamKind.TEXT and text.event.text == "hel"
    added = codec.decode_stream_line(
        b'data: {"type":"response.output_item.added","output_index":1,"item":{"type":"function_call","id":"fc_1","call_id":"c1","name":"read"}}'
    )
    assert added.event is not None and added.event.kind is StreamKind.TOOL_CALL
    assert added.event.tool_call == ToolCallIR("c1", "read", "")
    delta = codec.decode_stream_line(
        b'data: {"type":"response.function_call_arguments.delta","output_index":1,"delta":"{\\"a\\"}"}'
    )
    assert delta.event is not None and delta.event.tool_call == ToolCallIR("", "", '{"a"}')
    completed = codec.decode_stream_line(
        b'data: {"type":"response.completed","response":{"output":[{"type":"function_call"}],"usage":{"input_tokens":4,"output_tokens":2}}}'
    )
    assert completed.done and completed.event is not None and completed.event.kind is StreamKind.FINISH
    assert completed.event.finish_reason == "tool_calls"
    assert completed.event.usage == UsageIR(4, 2, 0, 6)

    encoder = codec.new_stream_encoder()
    frames = encoder.encode(StreamEventIR(StreamKind.TEXT, text="hi"))
    assert b'"type":"response.created"' in frames and b'"type":"response.output_text.delta"' in frames
    frames = encoder.encode(StreamEventIR(StreamKind.TOOL_CALL, index=1, tool_call=ToolCallIR("c1", "read", "")))
    assert b'"type":"response.output_item.added"' in frames and b'"name":"read"' in frames
    frames = encoder.encode(StreamEventIR(StreamKind.TOOL_CALL, index=1, tool_call=ToolCallIR("", "", "{}")))
    assert b'"type":"response.function_call_arguments.delta"' in frames
    frames = encoder.encode(StreamEventIR(StreamKind.FINISH, finish_reason="tool_calls", usage=UsageIR(4, 2, 0, 6)))
    assert b'"type":"response.completed"' in frames and b'"call_id":"c1"' in frames
    assert b'"usage"' in frames
    assert encoder.finish() == b""


def test_chat_stream_encoder_densifies_tool_indices() -> None:
    """上游跳号的工具索引被压成从 0 连续的 tool_calls[].index。"""
    encoder = codec_for(Protocol.CHAT).new_stream_encoder()
    seen: list[int] = []
    for event in (
        StreamEventIR(StreamKind.TOOL_CALL, index=1, tool_call=ToolCallIR("c1", "read", "")),
        StreamEventIR(StreamKind.TOOL_CALL, index=1, tool_call=ToolCallIR("", "", "{}")),
        StreamEventIR(StreamKind.TOOL_CALL, index=3, tool_call=ToolCallIR("c2", "bash", "")),
        StreamEventIR(StreamKind.TOOL_CALL, index=3, tool_call=ToolCallIR("", "", "{}")),
    ):
        frame = loads(encoder.encode(event))
        seen.append(frame["choices"][0]["delta"]["tool_calls"][0]["index"])
    assert seen == [0, 0, 1, 1]
