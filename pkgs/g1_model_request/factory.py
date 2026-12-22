"""模型会话工厂：按 turn 的 RequestConfig 创建独占的 ModelSession。"""

from __future__ import annotations

from g0_core.harness_types import model_contract as types
from g0_core.harness_types.model_contract import Model, RequestConfig

from .backend import ModelBackend
from .openai_model import OpenAiConfig, OpenAiModel


class _Session:
    """每个 turn 独占的模型会话；cancel 后 model 仍可用，由调用方检查取消位。"""

    def __init__(self, model: OpenAiModel) -> None:
        self._model = model
        self._cancelled = False

    @property
    def model(self) -> Model:
        """返回底层模型实现。"""
        return self._model

    def cancel(self) -> None:
        """置取消位（进行中的请求由后端/调用方观察）。"""
        self._cancelled = True

    def close(self) -> None:
        """结束会话并置取消位。"""
        self._cancelled = True


class _Factory:
    def __init__(self, backend: ModelBackend) -> None:
        self._backend = backend

    def create(self, config: RequestConfig) -> types.ModelSession:
        """按 turn 配置创建会话：模型名来自 RequestConfig。"""
        return _Session(OpenAiModel(OpenAiConfig(model=config.model or "", backend=self._backend), config))


def factory(backend: ModelBackend) -> types.ModelFactory:
    """返回 ModelFactory：按 turn 的 RequestConfig 创建模型会话。"""
    return _Factory(backend)
