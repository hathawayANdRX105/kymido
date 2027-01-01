"""`context` 工具壳：一个名字、action 分发的内部会话编排工具。

读取会话与上下文编排是两个权限面 → 两个工具（`session_history` 读、
`context` 写）；同一权限面内的动作用 action 参数区分，不再多拆工具。
工具名是模型视角的动作词（编排上下文产物），不是系统内部名词。
壳只做三件事：把 Tool 契约（Call/Result）适配到动作函数、按 action 分发、
把校验失败（ToolError/ArgsError）转成 failed 结果让内部循环继续。
section 编排逻辑在 section.py / commit.py。

设计要点：九个 section（objective / requirements / decisions / completed /
active / blocked / next_move / relevant_files / important_context），write 后写
覆盖，drop 清空，show 看草稿或编译后的定稿，commit 定稿。定稿是纯文本——编译时
剥掉 [seq=N] / [focus=K] 引用、去掉 markdown 标题、压缩空行，索引块不进正文。
引用校验：[seq=N] 必须是本次压缩范围内真实存在的 record id，[focus=K] 必须是
声明过的 focus；支持 [seq=10-15] / [seq=10..15] 区间与逗号合并写法，展开后逐个
校验（倒序、跨度 >1000、越界都报错）。内部会话跨压缩续写：上一份定稿作为
PRIOR HANDOFF CONTEXT，新摘要是在它基础上更新而不是从零开始（否则第二次压缩会
丢掉目标）；压缩时把当前 target/focus 状态块塞进 prompt，未完成的工作必须带进交接。
"""

from __future__ import annotations


from g0_core.harness_types.prompt_contract import PromptCatalog
from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, ToolError
from g1_harness_tools.common.args import ArgsError, arg_string, parse_args
from g1_harness_tools.common.results import make_result

from .state import SECTIONS

CONTEXT_NAME = "context"


ACTIONS = ("write", "drop", "show", "commit")

# 内部会话白名单：internal turn 的 sent_tools 只保留这些名字（一个权限面一个工具）。
INNER_TOOL_NAMES = (CONTEXT_NAME,)


class CompactionTool:
    """内部会话编排工具（工具名 context）：结构化 section 写/改/删、commit 定稿。"""

    name = CONTEXT_NAME

    @property
    def description(self) -> str:
        """工具描述（构造注入的 catalog，prompts/tools/context.md，取用时读、reload 生效）。"""
        return self._prompts.text("tools/context")
    risk = Risk.WRITE
    parameters = Parameters(
        properties=(
            Property("action", Kind.STRING, "write | drop | show | commit", enum_values=ACTIONS),
            Property("section", Kind.STRING, "section name for action section, drop and show, optional for show", enum_values=SECTIONS),
            Property("text", Kind.STRING, "terse markdown bullets for that section, for action=write"),
            Property("compiled", Kind.BOOLEAN, "true = show the compiled final text, for action=show"),
        ),
        required=("action",),
    )

    def __init__(self, session_tools, *, prompts: PromptCatalog) -> None:
        """session_tools 是内部会话编排器构造的共享上下文（状态 + 校验）；`prompts` 是注入的提示目录。"""
        self._session_tools = session_tools
        self._prompts = prompts

    # ---- Tool 契约 ----
    def invoke(self, call: Call, env: Env) -> Result:
        """按 action 分发；未知 action 与非法参数都返回失败结果（循环继续）。"""
        del env  # 内部会话无 cwd 依赖
        try:
            args = parse_args(call)
            action = arg_string(args, "action")
            match action:
                case "write":
                    from .section import section

                    return make_result(call, section(self._session_tools, args))
                case "drop":
                    from .section import drop

                    return make_result(call, drop(self._session_tools, args))
                case "show":
                    from .section import show

                    return make_result(call, show(self._session_tools, args))
                case "commit":
                    from .commit import commit

                    return make_result(call, commit(self._session_tools))
                case _:
                    raise ToolError("action must be write | drop | show | commit")
        except (ToolError, ArgsError) as exc:
            return make_result(call, f"context failed: {exc}", failed=True)


def build_inner_tools(session_tools, *, prompts: PromptCatalog) -> tuple["CompactionTool", ...]:
    """内部会话的完整白名单工具表：一个权限面一个工具（`context` 写）。"""
    return (CompactionTool(session_tools, prompts=prompts),)
