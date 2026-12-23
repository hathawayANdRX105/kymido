"""数据库行值与代码字段的规范化读取。"""

from __future__ import annotations

from typing import Any


def nullable_real(row: dict[str, Any], name: str) -> float | None:
    """读可空 REAL 列：NULL 返回 None。"""
    value = row.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("wrong type")
    return float(value)


def nullable_bool(row: dict[str, Any], name: str) -> bool | None:
    """读可空 BOOL 列：NULL 返回 None，整数 0/1 转布尔。"""
    value = row.get(name)
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    raise TypeError("wrong type")


def _valid_currency_code(code: str) -> bool:
    if not code or len(code) > 16 or not code[0].isascii() or not code[0].isalpha() or not code[0].isupper():
        return False
    for ch in code[1:]:
        if not ch.isascii() or not (ch.isalnum() or ch == "_") or ch.islower():
            return False
    return True


def normalize_code(raw: str) -> str | None:
    """币种/单位代码：去首尾空白、转大写，拒绝非法格式。"""
    code = raw.strip().upper()
    return code if _valid_currency_code(code) else None
