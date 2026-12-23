"""工具结果构造。"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import Call, Result


def make_result(call: Call, output: str, failed: bool = False) -> Result:
    """构造工具结果：call_id 取自原调用。"""
    return Result(call_id=call.id, output=output, failed=failed)
