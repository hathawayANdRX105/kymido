"""`commit` 动作的执行逻辑：内部会话的提交握手与定稿编译。

真正的落库由编排器在收到 commit 后执行；这里做握手校验（objective 已写 +
本轮无失败）、把 sections 编译成**给下一个模型的干净上下文**（无 markdown
标题、无索引块、无 [seq=N]/[focus=K] 引用标记——那些只是校验与查询用的
元数据，存库不进正文），并封存草稿。
"""

from __future__ import annotations

import re

from g0_core.harness_types.tool_contract import ToolError

from .state import SECTIONS, CompactionSessionTools

# 编译顺序：定稿的段落顺序（内容读起来是 目标→约束→决定→状态→下一步→文件→注意）。
_COMPILE_ORDER = (
    "objective",
    "requirements",
    "decisions",
    "completed",
    "active",
    "blocked",
    "next_move",
    "relevant_files",
    "important_context",
)

# Work State 的三个子段共享一个「Work State」前缀。
_WORK_STATE = ("completed", "active", "blocked")

# section 名 → 定稿段名（纯文本标签，不带 markdown 标记）。
_LABELS = {
    "objective": "Objective",
    "requirements": "Requirements",
    "decisions": "Decisions",
    "completed": "Completed",
    "active": "Active",
    "blocked": "Blocked",
    "next_move": "Next Move",
    "relevant_files": "Relevant Files",
    "important_context": "Important Context",
}

# 正文里要去掉的引用标记（[seq=N] / [focus=K] / 合并形式 [seq=35,36]，含周围空白）。
_REF_MARK_RE = re.compile(r"\s*\[(?:seq|focus)=\d+(?:\s*(?:[,，、]|\.\.|-)\s*\d+)*\]")
# 行首 markdown 标题标记（模型有时会把标题写进 text）。
_HEADING_MARK_RE = re.compile(r"^\s{0,3}#{1,6}\s+")


def clean_section_text(text: str) -> str:
    """去掉模型写进 section 的格式噪音：引用标记、markdown 标题标记、多余空行。

    - `[seq=N]` / `[focus=K]` 引用从正文去掉（引用本身已校验并存在 refs 里）；
    - 纯 markdown 标题行（`#`/`##` 开头）整行丢掉（定稿是纯文本段落，不是文档）；
    - 每行去尾随空白；连续空行压成一行空行；整段去首尾空白。
    """
    lines: list[str] = []
    for raw in text.splitlines():
        if _HEADING_MARK_RE.match(raw):
            continue
        line = _REF_MARK_RE.sub("", raw).rstrip()
        if not line.strip():
            if lines and lines[-1] != "":
                lines.append("")
            continue
        lines.append(line)
    while lines and lines[-1] == "":
        lines.pop()
    while lines and lines[0] == "":
        lines.pop(0)
    return "\n".join(lines)


def compile_sections(session_tools: CompactionSessionTools) -> str:
    """把草稿 sections 编译成给下一个模型的干净上下文（纯文本段落）。

    objective 缺失由 commit 先行拒绝；其余 section 空则整段省略。
    输出形如：

        Objective
        - ...

        Active
        - ...

    没有 markdown 标题（`##`）、没有索引块、没有引用标记。
    """
    blocks: list[str] = []
    for name in _COMPILE_ORDER:
        draft = session_tools.state.sections.get(name)
        if draft is None:
            continue
        body = clean_section_text(draft.text)
        if not body:
            continue
        blocks.append(f"{_LABELS[name]}\n{body}")
    return "\n\n".join(blocks)


def commit(session_tools: CompactionSessionTools) -> str:
    """提交握手：objective 已写且本轮无失败；通过则封存草稿。"""
    state = session_tools.state
    if not state.section_written("objective"):
        raise ToolError("commit requires the objective section first (action=section, section=objective)")
    if not state.round_clean:
        reasons = "；".join(f"{result.output}" for result in state.round_failures if result.failed)
        raise ToolError(f"this round has failed actions, fix them first: {reasons}")
    if not clean_section_text(state.sections["objective"].text):
        raise ToolError("objective section is empty after cleaning; write the objective again")
    state.committed = True
    return f"ready: {len(state.sections)} sections ({', '.join(name for name in SECTIONS if name in state.sections)})"
