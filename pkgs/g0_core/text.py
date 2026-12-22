"""文本查找小工具。"""

from __future__ import annotations


def contains(items: tuple[str, ...] | list[str], value: str) -> bool:
    """线性查找：value 等于列表任一项时返回 True。"""
    return value in items
