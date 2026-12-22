"""g1_model_request.protocol —— 协议格式的统一抽象（IR + 每格式一个双向 codec）。

仅 re-export；编码规则在 ir.py 与各格式模块里，registry.py 负责登记与查找。
"""

from .ir import (
    DecodedStream,
    FinishReason,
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
from .registry import (
    Codec,
    StreamEncoder,
    UnsupportedProtocol,
    codec_for,
    protocol_for_channel_type,
    protocol_for_path,
    register,
)
