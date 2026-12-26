"""工具调用的 JSON 参数解析与取值。

空值口径（踩过的坑，改动前先读）：
模型经常把「这个参数可省略」误解成「传空串 ""」，而不是「根本不传这个 key」。
于是可选参数变成 ""，要么类型校验失败（integer 收到 ""），要么被当成有效的空字符串
（比如 summary 的 section="" → 去找名字为空串的段 → 一直报错 → 模型陷入重复调用的
幻觉循环）。所以约定：**空串 / 纯空白 / null 一律等于没传**——
- 可选参数：由 `drop_omitted_optional` 在 dispatch 校验前删掉，按默认值走（可省就忽略）；
- 必填参数：不会删，由 `validate_arguments` 报缺失（不可以省就报错）。
`arg_string` 也把空串归一到 None 作为兜底（直接调 invoke 的路径同样安全）。
"""

from __future__ import annotations

import json
from typing import Any

from g0_core.harness_types.tool_contract import Call, Tool

# 空值判定：None / 纯空白字符串都算「没传」。
def is_blank(value: object) -> bool:
    """value 是否是「没传」的空值：None 或空串/纯空白字符串。"""
    if value is None:
        return True
    return isinstance(value, str) and not value.strip()


class ArgsError(ValueError):
    """arguments 不是合法 JSON 对象。"""


def parse_args(call: Call) -> dict[str, Any]:
    """解析 call.arguments 为 JSON 对象；非法抛 ArgsError。空串/纯空白按空对象 {} 处理。"""
    raw = call.arguments if isinstance(call.arguments, str) else ""
    if not raw.strip():
        return {}
    try:
        value = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise ArgsError("invalid arguments") from exc
    if not isinstance(value, dict):
        raise ArgsError("invalid arguments")
    return value


def arg_string(args: dict[str, Any], name: str) -> str | None:
    """取对象的字符串字段；缺失、类型不符或空串/纯空白都返回 None（空 = 没传）。"""
    value = args.get(name)
    if isinstance(value, str):
        return value if value.strip() else None
    return None


def arg_boolean(args: dict[str, Any], name: str) -> bool | None:
    """取对象的布尔字段；缺失或类型不符返回 None。"""
    value = args.get(name)
    return value if isinstance(value, bool) else None


def arg_integer(args: dict[str, Any], name: str) -> int | None:
    """取对象的整数字段；缺失、类型不符或空串都返回 None（空 = 没传）。"""
    value = args.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def drop_omitted_optional(tool: Tool, args: dict[str, Any]) -> dict[str, Any]:
    """可选参数传了空值（None / "" / 纯空白）就当没传：删掉这个 key。

    必填参数不动（空值留给 validate_arguments 报缺失，或工具自己报错）。见模块
    docstring 的「空值口径」。
    """
    required = set(tool.parameters.required)
    cleaned: dict[str, Any] = {}
    for name, value in args.items():
        if name not in required and is_blank(value):
            continue
        cleaned[name] = value
    return cleaned
