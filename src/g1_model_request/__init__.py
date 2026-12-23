"""g1_model_request —— 模型请求实现：OpenAI 兼容请求编码、SSE 解析与模型后端调用。

仅 re-export。
"""

from . import backend, factory, forward, history_messages, openai_model, protocol, response_parser, routing, sse, upstream
from .backend import BackendResponse, ModelBackend
from .factory import factory
from .forward import AllCandidatesUnavailable, Forwarder, ForwarderBackend, ForwardResult, InvalidRequest, ModelNotFound, UsageRecord
from .history_messages import append_history, build_tools
from .openai_model import OpenAiConfig, OpenAiModel
from .protocol import ir as protocol_ir
from .protocol import registry as protocol_registry
from .response_parser import check_terminal_reason, parse_response
from .sse import Accumulator, read_sse
