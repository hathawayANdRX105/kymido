"""Prompt 契约：系统提示的来源与渲染。

静态文本与动态渲染统一成一个 `render(view)` 入口，返回的文本总是 str，
调用方无需区分来源。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from g1_state import View

DEFAULT_TEXT = (
    "You are a helpful coding agent. The turn ends only when you call complete_task, exactly once — "
    "always, even for a plain conversational reply with no task at all; the conversation never ends on "
    "text alone. The text in the complete_task response is the final report itself; never write meta "
    "commentary like 'now I will call complete_task' there. Put the final reply in the text of that "
    "same response and call no other tool there. If you already wrote the final reply in a previous "
    "message, call complete_task with no extra text."
)


class PromptRenderError(Exception):
    """动态 Prompt 渲染失败。"""


@dataclass(frozen=True, slots=True)
class Prompt:
    """系统提示来源：`render_fn` 为 None 时使用静态文本，否则每次请求前按视图渲染。"""

    text: str = DEFAULT_TEXT
    render_fn: Callable[[View], str] | None = None

    @classmethod
    def of(cls, text: str) -> Prompt:
        """静态文本构造。"""
        return cls(text=text)

    @classmethod
    def default(cls) -> Prompt:
        """现行默认系统提示。"""
        return cls()

    def render(self, view: View) -> str:
        """渲染系统提示；渲染函数抛出的异常原样向调用方传播。"""
        if self.render_fn is None:
            return self.text
        return self.render_fn(view)
