"""JSON 值的读取、序列化与递归合并。"""

from __future__ import annotations

import json as _json
from typing import Any


def as_dict(value: Any) -> dict[str, Any]:
    """JSON 值当对象读：非 dict 返回空对象。"""
    if isinstance(value, dict):
        return value
    return {}


def as_list(value: Any) -> list[Any]:
    """JSON 值当数组读：非 list 返回空数组。"""
    if isinstance(value, list):
        return value
    return []


def parse_json(text: str) -> Any:
    """解析 JSON 文本；失败抛 ValueError（调用方按需转领域错误）。"""
    return _json.loads(text)


def parse_json_or(text: str, default: Any) -> Any:
    """解析 JSON 文本；畸形文本返回 default（数据库里的不透明 JSON 列用）。"""
    try:
        return _json.loads(text)
    except (ValueError, TypeError):
        return default


def json_text(value: Any) -> str:
    """把 JSON 值编码成紧凑文本（不转义非 ASCII）。"""
    return _json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def string_array_value(value: Any) -> list[str]:
    """把 JSON 数组值读成字符串列表；非字符串元素报错。"""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("invalid json array")
    return list(value)


def string_array(text: str) -> list[str]:
    """解析 JSON 字符串数组文本。"""
    return string_array_value(parse_json(text))


def merge_objects(base: Any, patch: Any) -> dict[str, Any]:
    """递归合并两个 JSON 对象：patch 覆盖 base 的同名键，嵌套对象逐层合并。"""
    match (base, patch):
        case (dict() as base_obj, dict() as patch_obj):
            pass
        case _:
            raise ValueError("invalid settings json")
    merged: dict[str, Any] = dict(base_obj)
    for key, value in patch_obj.items():
        match (merged.get(key), value):
            case (dict() as old_obj, dict() as new_obj):
                merged[key] = merge_objects(old_obj, new_obj)
            case _:
                merged[key] = value
    return merged
