"""`context` 白名单工具的装配入口：单工具壳、白名单名字与构造入口。

各动作的执行逻辑在 section.py / commit.py；壳在 tool.py。
"""

from __future__ import annotations

from .tool import CONTEXT_NAME, INNER_TOOL_NAMES, CompactionTool, build_inner_tools
