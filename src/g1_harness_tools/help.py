"""`help` 工具：列出本会话可用的工具（list）与查询某个工具的完整用法（query）。

常驻工具：不走门控（没有 ToolGate、不受压缩/旗标影响），每个 turn 都在工具表里。
- `help(action="list")`：列出本轮可用工具的名字与一句话说明（概览，不含参数表）；
- `help(action="query", tool="goal")`：返回该工具的完整描述、用法示例与参数表
  （名字、类型、必需/可省、枚举值、说明）。

数据来源：agent loop 在 `_preparing` 组好本 turn 的 `ctx.sent_tools` 后调用
`HelpTool.bind(sent_tools)`，所以 help 看到的就是模型这一轮**真正能调**的工具
（含 gate 解锁的 session_history 等），不会列出一个调了
会 tool not found 的名字。

为什么常驻：小模型经常在参数报错后反复瞎调。help 让它在失败时能自己查到
参数名/枚举/可选性，而不是猜；也和 goal 的 focus 预算提醒、连续 3 次工具失败
的 reminder 配合，把「失败 → 查描述 → 正确调用」变成一条可走的路。
"""

from __future__ import annotations

from collections.abc import Sequence

from g0_core.harness_types.prompt_contract import PromptCatalog
from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, Tool, ToolError
from g1_harness_tools.common.args import ArgsError, arg_string, parse_args
from g1_harness_tools.common.results import make_result

HELP_NAME = "help"


LIST = "list"
QUERY = "query"
_ACTIONS = (LIST, QUERY)


def _first_sentence(text: str) -> str:
    """描述的第一句（list 的一句话概览用）。"""
    one = " ".join(text.split())
    head = one.split(". ", 1)[0].strip()
    if not head.endswith("."):
        head += "."
    return head


class HelpTool:
    """列出可用工具（list）与查询单个工具的用法（query）；常驻，不走门控。"""

    name = HELP_NAME
    risk = Risk.READ
    parameters = Parameters(
        properties=(
            Property("action", Kind.STRING, "list or query, omit it for list", enum_values=_ACTIONS),
            Property("tool", Kind.STRING, "tool name from action=list, for action=query"),
        ),
        # action 可省：省略按 list 处理（与 invoke 一致；可省就忽略，别报 missing）。
        required=(),
    )

    def __init__(self, *, prompts: PromptCatalog) -> None:
        """初始为空工具表（bind 后才知道本轮能用什么）；`prompts` 是注入的提示目录。"""
        self._tools: tuple[Tool, ...] = ()
        self._prompts = prompts

    @property
    def description(self) -> str:
        """工具描述（构造注入的 catalog，prompts/tools/help.md，取用时读、reload 生效）。"""
        return self._prompts.text("tools/help")

    def bind(self, tools: Sequence[Tool]) -> None:
        """agent loop 每 turn 组好 sent_tools 后调用：help 以这一轮真正可用的工具为准。"""
        self._tools = tuple(tools)

    def _list(self) -> str:
        """本轮可用工具的名字 + 一句话说明（按工具表顺序）。"""
        if not self._tools:
            return "no tools available"
        lines = [f"{len(self._tools)} tools:"]
        lines.extend(f"- {tool.name}: {_first_sentence(tool.description)}" for tool in self._tools)
        return "\n".join(lines)

    def _manual(self, tool: Tool) -> str | None:
        """工具的手册全文；没有手册返回 None。

        push 描述（tools/*.md，随 tools 数组发出去的那一句）只写目的与何时用，
        完整用法、示例、参数语义在这里，help(action="query") 才返回它。
        工具可以自带 `manual` 属性（带配置数值的渲染结果，如 goal），否则读
        prompts/manuals/<name>.md。
        """
        own = getattr(tool, "manual", None)
        if isinstance(own, str):
            return own
        try:
            return self._prompts.text(f"manuals/{tool.name}")
        except KeyError:
            return None

    def _describe(self, tool: Tool) -> str:
        """一个工具的完整用法 + 参数表（名字、类型、必需/可省、枚举值、说明）。"""
        manual = self._manual(tool)
        lines = [tool.name, manual if manual is not None else tool.description, ""]
        params = tool.parameters
        if not params.properties:
            lines.append("Parameters: none")
            return "\n".join(lines)
        lines.append("Parameters:")
        required = set(params.required)
        for prop in params.properties:
            flag = "required" if prop.name in required else "optional"
            enum = f", one of {', '.join(prop.enum_values)}" if prop.enum_values else ""
            lines.append(f"- {prop.name} ({prop.kind.json_name()}, {flag}{enum}): {prop.description}")
        return "\n".join(lines)

    def _query(self, name: str) -> str:
        """按名字查一个工具的完整用法；找不到时报错并列出已有名字。"""
        wanted = name.strip().lower()
        for tool in self._tools:
            if tool.name.lower() == wanted:
                return self._describe(tool)
        names = ", ".join(tool.name for tool in self._tools) or "none"
        raise ToolError(f"unknown tool {name!r}. Available: {names}")

    def invoke(self, call: Call, env: Env) -> Result:
        """help：action=list 列工具，action=query 查一个工具的完整描述与参数表。"""
        del env
        try:
            args = parse_args(call)
            action = arg_string(args, "action") or LIST
            match action:
                case "list":
                    return make_result(call, self._list())
                case "query":
                    name = arg_string(args, "tool")
                    if name is None:
                        raise ToolError("query requires tool, a name from action list")
                    return make_result(call, self._query(name))
                case _:
                    raise ToolError("action must be list | query")
        except (ToolError, ArgsError) as exc:
            return make_result(call, f"help failed: {exc}", failed=True)
