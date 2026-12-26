"""`context` 工具壳：一个名字、action 分发的内部会话编排工具。

读取会话与上下文编排是两个权限面 → 两个工具（`session_history` 读、
`context` 写）；同一权限面内的动作用 action 参数区分，不再多拆工具。
工具名是模型视角的动作词（编排上下文产物），不是系统内部名词。
壳只做三件事：把 Tool 契约（Call/Result）适配到动作函数、按 action 分发、
把校验失败（ToolError/ArgsError）转成 failed 结果让内部循环继续。
section 编排逻辑在 section.py / commit.py。
"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, ToolError
from g1_harness_tools.common.args import ArgsError, arg_string, parse_args
from g1_harness_tools.common.results import make_result

from .state import SECTIONS

CONTEXT_NAME = "context"

CONTEXT_DESCRIPTION = (
    "Context-compaction orchestration tool: compose the structured handoff\n"
    "context section by section (the only writable tool of the internal\n"
    "compaction session). Actions:\n"
    "- write(section, text): write or rewrite one structural section; a\n"
    "  later call overwrites the whole section (last write wins).\n"
    "- drop(section): delete a written section (rewrite to modify).\n"
    "- show(section?, compiled?): view the composed content so far: with section\n"
    "  returns that section's current text; compiled=true returns the final\n"
    "  compiled text (what the next model will see); without both lists every\n"
    "  written section.\n"
    "- commit(): finalize; requires the objective section and a clean round.\n"
    "Text rules (the final context is PLAIN TEXT read by the next model):\n"
    "- one line per point, short and concrete; no prose paragraphs;\n"
    "- do NOT write markdown headings (#), tables, code fences or section\n"
    "  titles; the section name is already the label;\n"
    "- write what the next model needs to CONTINUE the work: goal, decided\n"
    "  constraints, what is done, what is in progress or blocked, next step,\n"
    "  files that matter, facts not visible from the code;\n"
    "- do NOT narrate the conversation turn by turn, do NOT restate the\n"
    "  compaction process, do NOT list raw tool calls or indexes.\n"
    "Sections: objective (the task, 1-2 sentences), requirements (constraints,\n"
    "preferences, scope), decisions (what was decided and why), completed /\n"
    "active / blocked (work state), next_move (ordered next actions),\n"
    "relevant_files (path: why, up to 15), important_context (facts that\n"
    "cannot easily be looked up).\n"
    "References: you may cite [seq=N] (a real anchor in the rendered history)\n"
    "or [focus=K] (a declared focus id) when a point needs a lookup handle.\n"
    "They are validated on write (a wrong one fails with the exact bad id) and\n"
    "are stripped from the final context; the final context must read cleanly\n"
    "without them. Do not put them on every line.\n"
    "Section enum: " + ", ".join(SECTIONS) + "."
)

ACTIONS = ("write", "drop", "show", "commit")

# 内部会话白名单：internal turn 的 sent_tools 只保留这些名字（一个权限面一个工具）。
INNER_TOOL_NAMES = (CONTEXT_NAME,)


class CompactionTool:
    """内部会话编排工具（工具名 context）：结构化 section 写/改/删、commit 定稿。"""

    name = CONTEXT_NAME
    description: str = CONTEXT_DESCRIPTION
    risk = Risk.WRITE
    parameters = Parameters(
        properties=(
            Property("action", Kind.STRING, "write | drop | show | commit", enum_values=ACTIONS),
            Property("section", Kind.STRING, "section name, for actions section / drop / show (optional for show)", enum_values=SECTIONS),
            Property("text", Kind.STRING, "terse markdown bullets for that section, for action=write"),
            Property("compiled", Kind.BOOLEAN, "true = show the compiled final text, for action=show"),
        ),
        required=("action",),
    )

    def __init__(self, session_tools) -> None:
        """session_tools 是内部会话编排器构造的共享上下文（状态 + 校验）。"""
        self._session_tools = session_tools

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


def build_inner_tools(session_tools) -> tuple["CompactionTool", ...]:
    """内部会话的完整白名单工具表：一个权限面一个工具（`context` 写）。"""
    return (CompactionTool(session_tools),)
