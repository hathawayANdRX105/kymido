"""工具实现共用的辅助：参数解析、结果构造、路径边界。"""

from __future__ import annotations

import json
import os
from typing import Any

from g0_core.harness_types.tool_contract import Call, Env, Result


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


def make_result(call: Call, output: str, failed: bool = False) -> Result:
    """构造工具结果：call_id 取自原调用。"""
    return Result(call_id=call.id, output=output, failed=failed)


class OutsideCwd(Exception):
    """词法规范化后越出会话 cwd；消息即回给模型的稳定文本。"""


OUTSIDE_CWD_MESSAGE = "path is outside the session cwd"


def resolve_in_cwd(env: Env, path: str) -> str:
    """词法规范化后必须落在会话 cwd 内。`..` 逃逸、绝对路径指向别处都拒绝。

    只做路径规范化（`os.path.normpath`），不解析符号链接——cwd 内的软链指向
    外部时仍会生效，这是有意的简化。
    """
    base = env.cwd if os.path.isabs(env.cwd) else os.path.join(os.getcwd(), env.cwd)
    base = os.path.normpath(base)
    joined = path if os.path.isabs(path) else os.path.join(base, path)
    resolved = os.path.normpath(joined)
    if resolved == base:
        return resolved
    if base == os.sep:
        return resolved
    if not resolved.startswith(base):
        raise OutsideCwd(OUTSIDE_CWD_MESSAGE)
    if len(resolved) <= len(base) or resolved[len(base)] != os.sep:
        raise OutsideCwd(OUTSIDE_CWD_MESSAGE)
    return resolved
