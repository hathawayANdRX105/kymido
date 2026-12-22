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


def test_protocol_for_channel_type() -> None:
    """渠道类型映射到上游协议：claude→messages、gemini→gemini、空→chat、未知→passthrough。"""
    assert protocol_for_channel_type("openai") is Protocol.CHAT
    assert protocol_for_channel_type("openai-responses") is Protocol.RESPONSES
    assert protocol_for_channel_type("claude") is Protocol.MESSAGES
    assert protocol_for_channel_type(" Anthropic ") is Protocol.MESSAGES
    assert protocol_for_channel_type("google") is Protocol.GEMINI
    assert protocol_for_channel_type("") is Protocol.CHAT
    assert protocol_for_channel_type("weird") is Protocol.PASSTHROUGH


def test_codec_for_unimplemented_protocol_raises() -> None:
    """尚未实现 codec 的格式（responses / gemini）抛 UnsupportedProtocol。"""
    with pytest.raises(UnsupportedProtocol):
        codec_for(Protocol.RESPONSES)
    with pytest.raises(UnsupportedProtocol):
        codec_for(Protocol.GEMINI)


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
