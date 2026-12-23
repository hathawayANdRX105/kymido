"""工具路径边界：解析后的路径必须落在会话 cwd 内。"""

from __future__ import annotations

import os

from g0_core.harness_types.tool_contract import Env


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
