"""PromptCatalog 契约：面向模型的提示文本怎么被「取」，不关心「存在哪」。

方向问题的解法在这一份协议里：文本的唯一所有者是 `g1_prompt`（注册表 +
`prompts/*.md`），但任何被低层（g1 的工具、g1 的压缩阶段）使用的对象，
只能依赖这个 g0 契约——具体实现由消费方组装时传进来，不许低层自己伸手
到 `g1_prompt` 去拿。

依赖方向因此合法且单向：g1_harness_tools / g1_harness_context 只 import
g0_core；g2_harness_runtime、g3_router、apps 负责把 g1_prompt 的实现接进去。

调用时机约定：`text()` / `render()` 必须在「取用时」求值（property/函数体内），
不能在模块加载时缓存字符串——否则 reload 对已构造对象失效。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class PromptCatalog(Protocol):
    """提示文本目录：key 是 prompts/ 下的相对路径（去掉 .md）。

    `text(key)` 缺 key 抛 KeyError（代码 bug，不是运行时分支）；
    `render(key, **values)` 按 `{{name}}` 替换，缺变量在替换前抛 KeyError。
    """

    def text(self, key: str) -> str:
        """一段提示的原文。"""
        ...

    def render(self, key: str, **values: object) -> str:
        """一段提示按 `{{name}}` 渲染后的文本。"""
        ...
