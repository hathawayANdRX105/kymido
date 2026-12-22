"""协议注册表与 codec 契约：统一各格式的解码/编码接口。

每种格式只实现一个双向 codec（本格式 ⇄ IR）；跨协议转发是两跳
`src.decode → IR → dst.encode`，因此 N 种格式只需 N 个实现。
"""

from __future__ import annotations

import importlib
from typing import Protocol as TypingProtocol

from .ir import DecodedStream, Protocol, RequestIR, ResponseIR, StreamEventIR


class UnsupportedProtocol(Exception):
    """该格式尚未实现 codec。"""

    def __init__(self, protocol: Protocol) -> None:
        super().__init__(f"unsupported protocol: {protocol}")
        self.protocol = protocol


class StreamEncoder(TypingProtocol):
    """把 IR 流事件编码回目标格式的 SSE 帧；每条流一个实例，可持有跨事件状态。"""

    def encode(self, event: StreamEventIR) -> bytes:
        """编码一条事件（返回完整帧，可能为空）。"""
        ...

    def finish(self) -> bytes:
        """流结束时补齐终态帧（finish / done）。"""
        ...


class Codec(TypingProtocol):
    """一种协议格式的双向编解码器。"""

    protocol: Protocol

    def decode_request(self, body: bytes) -> RequestIR:
        """把本格式的请求体解码成 IR。"""
        ...

    def encode_request(self, ir: RequestIR) -> bytes:
        """把 IR 编码成本格式的请求体。"""
        ...

    def decode_response(self, body: bytes) -> ResponseIR:
        """把本格式的完整响应解码成 IR。"""
        ...

    def encode_response(self, ir: ResponseIR) -> bytes:
        """把 IR 编码成本格式的完整响应。"""
        ...

    def decode_stream_line(self, line: bytes) -> DecodedStream:
        """解码一行流式数据；非数据行返回空结果，`[DONE]` 返回 done。"""
        ...

    def new_stream_encoder(self) -> StreamEncoder:
        """为一条新流创建编码器。"""
        ...


# 入站路径前缀 → 协议。未知路径按 passthrough 原样转发。
_PATH_PROTOCOLS: tuple[tuple[str, Protocol], ...] = (
    ("/v1/chat/completions", Protocol.CHAT),
    ("/v1/responses", Protocol.RESPONSES),
    ("/v1/messages", Protocol.MESSAGES),
    ("/v1beta", Protocol.GEMINI),
)

# 协议 → 实现模块名（同目录）；codec_for 首次使用时按需导入并完成登记。
_CODEC_MODULES: dict[Protocol, str] = {
    Protocol.CHAT: "chat",
    Protocol.RESPONSES: "responses",
    Protocol.MESSAGES: "messages",
    Protocol.GEMINI: "gemini",
    Protocol.PASSTHROUGH: "passthrough",
}

# 渠道类型别名 → 协议。空类型按 openai chat 处理，未知类型 passthrough。
_CHANNEL_PROTOCOLS: dict[str, Protocol] = {
    "openai": Protocol.CHAT,
    "openai-responses": Protocol.RESPONSES,
    "openai-resp": Protocol.RESPONSES,
    "responses": Protocol.RESPONSES,
    "anthropic": Protocol.MESSAGES,
    "claude": Protocol.MESSAGES,
    "gemini": Protocol.GEMINI,
    "google": Protocol.GEMINI,
}

_REGISTRY: dict[Protocol, Codec] = {}


def register(codec: Codec) -> None:
    """登记一个 codec（模块导入时由各格式文件调用）。"""
    _REGISTRY[codec.protocol] = codec


def codec_for(protocol: Protocol) -> Codec:
    """按协议取 codec；首次使用时导入实现模块，未实现的格式抛 UnsupportedProtocol。"""
    codec = _REGISTRY.get(protocol)
    if codec is None:
        module = _CODEC_MODULES.get(protocol)
        if module is not None:
            try:
                importlib.import_module(f".{module}", __package__)
            except ModuleNotFoundError:
                pass
            codec = _REGISTRY.get(protocol)
    if codec is None:
        raise UnsupportedProtocol(protocol)
    return codec


# 这些子路径不是补全接口（只统计 token），必须原样转发，不能被前缀匹配成对话请求。
_PASSTHROUGH_PATHS = frozenset({"/v1/messages/count_tokens", "/v1/responses/input_tokens"})


def protocol_for_path(path: str) -> Protocol:
    """入站路径 → 协议；未知路径与 token 计数子路径是 passthrough。"""
    if path in _PASSTHROUGH_PATHS:
        return Protocol.PASSTHROUGH
    for prefix, protocol in _PATH_PROTOCOLS:
        if path == prefix or path.startswith(prefix + "/"):
            return protocol
    return Protocol.PASSTHROUGH


def protocol_for_channel_type(channel_type: str) -> Protocol:
    """渠道类型 → 上游协议；空类型按 chat，未知类型 passthrough。"""
    text = channel_type.strip().lower()
    if not text:
        return Protocol.CHAT
    return _CHANNEL_PROTOCOLS.get(text, Protocol.PASSTHROUGH)
