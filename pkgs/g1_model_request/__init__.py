"""g1_model_request —— 模型请求实现：OpenAI 兼容请求编码、SSE 解析与模型后端调用。

仅 re-export。
"""

from . import inference, messages, protocol, routing, sse
from .inference import BackendResponse, ModelBackend, OpenAiConfig, OpenAiModel, factory
from .messages import append_history, build_tools, parse_response
from .sse import Accumulator, read_sse
