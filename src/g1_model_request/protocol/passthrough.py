"""Passthrough 协议：不解析内容，请求与响应原样转发。

只有需要读取模型名或统计流帧时才做最小解析；codec 的 encode/decode 都是
恒等变换，流式按行原样返回。
"""

from __future__ import annotations

from .ir import DecodedStream, Protocol, RequestIR, ResponseIR, StreamEventIR, StreamKind
from .registry import register


class PassthroughCodec:
    """原样转发的 codec：IR 只承载原始字节。"""

    protocol = Protocol.PASSTHROUGH

    def decode_request(self, body: bytes) -> RequestIR:
        """把原始请求体包成 IR（model 为空，由调用方决定转发目标）。"""
        return RequestIR(model="", extra={"raw": body.decode("utf-8", "replace")})

    def encode_request(self, ir: RequestIR) -> bytes:
        """取回原始请求字节。"""
        raw = ir.extra.get("raw", "")
        return raw.encode("utf-8") if isinstance(raw, str) else b""

    def decode_response(self, body: bytes) -> ResponseIR:
        """把原始响应体包成 IR（文本字段即原始文本）。"""
        return ResponseIR(text=body.decode("utf-8", "replace"))

    def encode_response(self, ir: ResponseIR) -> bytes:
        """取回原始响应字节。"""
        return ir.text.encode("utf-8")

    def decode_stream_line(self, line: bytes) -> DecodedStream:
        """按行原样返回（TEXT 事件即该行原文）。"""
        if not line:
            return DecodedStream()
        return DecodedStream(StreamEventIR(StreamKind.TEXT, text=line.decode("utf-8", "replace")))

    def new_stream_encoder(self) -> PassthroughStreamEncoder:
        """创建原样输出编码器。"""
        return PassthroughStreamEncoder()


class PassthroughStreamEncoder:
    """原样输出：事件文本直接写回，finish 无额外帧。"""

    def encode(self, event: StreamEventIR) -> bytes:
        """把事件文本原样编码成字节。"""
        return event.text.encode("utf-8")

    def finish(self) -> bytes:
        """原型转发没有终态帧。"""
        return b""


codec = PassthroughCodec()
register(codec)
