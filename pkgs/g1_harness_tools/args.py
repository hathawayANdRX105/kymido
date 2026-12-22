"""工具调用的 JSON 参数解析与取值。"""

from __future__ import annotations

import json
from typing import Any

from g0_core.harness_types.tool_contract import Call


class ArgsError(ValueError):
    """arguments 不是合法 JSON 对象。"""


def parse_args(call: Call) -> dict[str, Any]:
    """解析 call.arguments 为 JSON 对象；非法抛 ArgsError。"""
    try:
        value = json.loads(call.arguments)
    except (ValueError, TypeError) as exc:
        raise ArgsError("invalid arguments") from exc
    if not isinstance(value, dict):
        raise ArgsError("invalid arguments")
    return value


def arg_string(args: dict[str, Any], name: str) -> str | None:
    """取对象的字符串字段；缺失或类型不符返回 None。"""
    value = args.get(name)
    return value if isinstance(value, str) else None


def arg_boolean(args: dict[str, Any], name: str) -> bool | None:
    """取对象的布尔字段；缺失或类型不符返回 None。"""
    value = args.get(name)
    return value if isinstance(value, bool) else None


def arg_integer(args: dict[str, Any], name: str) -> int | None:
    """取对象的整数字段；缺失或类型不符返回 None。"""
    value = args.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value
