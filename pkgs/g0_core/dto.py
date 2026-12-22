"""线上请求/视图共享的小工具：Patch 保留字段「省略」与「显式 null」的区别。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Generic, TypeVar

T = TypeVar("T")


def page_dict(items: list[dict[str, Any]], total: int, page: int, size: int) -> dict[str, Any]:
    """分页响应的统一 JSON 形状：items / total / page / size。"""
    return {"items": items, "total": total, "page": page, "size": size}


class Patch(Generic[T]):
    """三态字段：missing（未提供）/ set（给了值）/ clear（显式 null）。"""

    __slots__ = ("_state", "_value")

    def __init__(self, state: str, value: Any = None) -> None:
        self._state = state
        self._value = value

    @classmethod
    def missing(cls) -> Patch[T]:
        """未提供的字段。"""
        return cls("missing")

    @classmethod
    def set(cls, value: T) -> Patch[T]:
        """显式给了值。"""
        return cls("set", value)

    @classmethod
    def clear(cls) -> Patch[T]:
        """显式 null：清空可空字段。"""
        return cls("clear")

    @classmethod
    def from_body(cls, body: dict[str, Any], key: str) -> Patch[Any]:
        """从 JSON 请求体取字段的三态：缺 key → missing，null → clear，其余 → set。"""
        if key not in body:
            return cls("missing")
        value = body[key]
        if value is None:
            return cls("clear")
        return cls("set", value)

    @property
    def state(self) -> str:
        """三态：missing / set / clear。"""
        return self._state

    def is_set(self) -> bool:
        """是否给了值。"""
        return self._state == "set"

    def value(self) -> Any:
        """set 状态下的值；其他状态为 None。"""
        return self._value

    def resolve(self, current: T) -> T:
        """set 取新值，其余保留当前值。"""
        if self._state == "set":
            value: T = self._value
            return value
        return current

    def resolve_nullable(self, current: T | None) -> T | None:
        """set 取新值，clear 清空为 None，missing 保留当前值。"""
        if self._state == "set":
            value: T = self._value
            return value
        if self._state == "clear":
            return None
        return current
