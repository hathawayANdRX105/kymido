"""`help` 工具：查询本会话可用工具的说明、用法示例与参数表。

常驻工具：不走门控（无 ToolGate、不受压缩状态/旗标影响），每 turn 都在工具表里。
`help()` 列出全部可用工具的一句话说明；`help(tool="goal")` 返回该工具的完整
描述（含示例）与参数表（名字、类型、必填/可省、说明）。

数据从哪来：agent loop 在 `_preparing` 组好本 turn 的 `ctx.sent_tools` 后调用
`help_tool.bind(ctx.sent_tools)`，help 看到的就是模型这一轮真正能用的工具
（含 gate 解锁的 session_history、注入的 complete_task 等）。
"""

from __future__ import annotations

from collections.abc import Sequence

from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, Tool, ToolError
from g1_harness_tools.common.args import ArgsError, arg_string, parse_args
from g1_harness_tools.common.results import make_result

HELP_NAME = "help"

HELP_DESCRIPTION = (
    "Look up how to use the tools of this session. Call it when a tool call failed or when you are unsure "
    "which tool, action or argument to use. Without arguments it lists every available tool with a short "
    "summary. Pass tool (a tool name) to get that tool's full description, its examples and its parameters "
    "(name, type, required or optional, meaning). Example: {\"tool\":\"goal\"}."
)


def _first_sentence(text: str) -> str:
    """描述的第一句（一句话概览用）。"""
    one = " ".join(text.split())
    head = one.split(". ", 1)[0].strip()
    if not head.endswith("."):
        head += "."
    return head


class HelpTool:
    """查询可用工具的说明、示例与参数表（常驻，不走门控）。"""

    name = HELP_NAME
    description = HELP_DESCRIPTION
    risk = Risk.READ
    parameters = Parameters(
        properties=(Property("tool", Kind.STRING, "name of a tool to describe in full; omit to list all tools"),),
        required=(),
    )

    def __init__(self) -> None:
        self._tools: tuple[Tool, ...] = ()

    def bind(self, tools: Sequence[Tool]) -> None:
        """agent loop 每 turn 组好 sent_tools 后调用：help 以这一轮真正可用的工具为准。"""
        self._tools = tuple(tools)

    def _overview(self) -> str:
        """全部可用工具的一句话列表。"""
        if not self._tools:
            return "no tools available"
        return "\n".join(f"- {tool.name}: {_first_sentence(tool.description)}" for tool in self._tools)

    @staticmethod
    def _describe(tool: Tool) -> str:
        """一个工具的完整描述 + 参数表（名字、类型、必填/可省、说明）。"""
        lines = [tool.name, tool.description, ""]
        params = tool.parameters
        if params.properties:
            lines.append("Parameters:")
            required = set(params.required)
            for prop in params.properties:
                flag = "required" if prop.name in required else "optional"
                enum = f", one of {', '.join(prop.enum_values)}" if prop.enum_values else ""
                lines.append(f"- {prop.name} ({prop.kind.json_name()}, {flag}{enum}): {prop.description}")
        else:
            lines.append("Parameters: none")
        return "\n".join(lines)

    def invoke(self, call: Call, env: Env) -> Result:
        """help：不给 tool 列全部工具；给 tool 返回该工具的完整描述与参数表。"""
        del env
        try:
            args = parse_args(call)
            name = arg_string(args, "tool")
            if name is None:
                return make_result(call, self._overview())
            wanted = name.strip().lower()
            for tool in self._tools:
                if tool.name.lower() == wanted:
                    return make_result(call, self._describe(tool))
            names = ", ".join(tool.name for tool in self._tools)
            raise ToolError(f"unknown tool {name!r}; available: {names}")
        except (ToolError, ArgsError) as exc:
            return make_result(call, f"help failed: {exc}", failed=True)
