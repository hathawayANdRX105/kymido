"""Prompt 注册表：面向模型的英文文本统一存 `prompts/` 目录，代码只留 key（i18n 模式）。

文本是产品的一部分，改文案不该动 Python：一个 prompt 一个 `.md` 文件，
git diff 清晰，评审看得见发给模型的确切变化（参照 omp 的 `prompts/*.md`）。

三条边界：

- **key 是稳定契约**。key 一旦被代码引用就不能改名、不能删；测试钉住
  「注册表里的 key 与 prompts/ 下的文件一一对应」（孤儿文件、悬空 key 都报错）。
- **条件在代码，文本在文件**。哪段提示何时出现是逻辑（gate 谓词、
  `goal_reminder` 的 interval 计数、协议纠正计数），留在调用方；
  注册表只回答「那段文本是什么」。
- **默认进程内加载一次**（`load()`），所以生产代码拿文本要走
  `render()`/`text()` 调用，不要在模块顶层 `text()`——那样 hot reload 就
  只对新导入生效。`reload()` 清缓存，reload 后调用方拿到的就是新文本。

渲染语法：`{{name}}` 替换为关键字参数的值，故意不用 str.format——文本里
全是 JSON 示例，单花括号是数据。未知变量名（`{{typo}}`）直接抛
`KeyError`，不产出残缺的提示词发给模型。
"""

from __future__ import annotations

import re
import threading
from pathlib import Path

# 提示文本的根目录：包内 prompts/（与本文件同级目录下的 prompts，见 PROMPTS_DIR）。
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

_lock = threading.Lock()
_cache: dict[str, str] | None = None

# 模板占位符：{{name}}。渲染前用它校验调用方是否给全了变量。
_PLACEHOLDERS = re.compile(r"\{\{(\w+)\}\}")


def load() -> dict[str, str]:
    """全部 `key → 原文`，进程内加载一次后走缓存。"""
    global _cache
    if _cache is None:
        with _lock:
            if _cache is None:
                _cache = {
                    p.relative_to(PROMPTS_DIR).with_suffix("").as_posix(): p.read_text(encoding="utf-8").rstrip("\n")
                    for p in sorted(PROMPTS_DIR.rglob("*.md"))
                }
    return _cache


def reload() -> None:
    """清缓存：下次 `load()` 重读磁盘（开发时改完文本不重启进程）。"""
    global _cache
    with _lock:
        _cache = None


def text(key: str) -> str:
    """一段提示的原文（文件尾换行已剥，编辑器保存不改变文本）。key 不存在是代码 bug，抛 KeyError。"""
    return load()[key]


def render(key: str, **values: object) -> str:
    """一段提示按 `{{name}}` 渲染后的文本。

    校验只看模板里的占位符，不在替换后的文本上扫——`prior`/`rendered` 这类
    注入值是对话内容，可能自带 `{{`，那不是缺变量。
    """
    template = text(key)
    missing = [name for name in _PLACEHOLDERS.findall(template) if name not in values]
    if missing:
        raise KeyError(f"prompt {key!r}: no value for {', '.join(missing)}")
    for name, value in values.items():
        template = template.replace("{{" + name + "}}", str(value))
    return template
