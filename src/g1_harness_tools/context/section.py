"""`section` 与 `drop` 动作的执行逻辑：结构化 section 的写/重写/删除。

section 是九枚举之一（SECTIONS）；写 = 新建或整段覆盖（后写为准），drop =
删除。文本里的 [seq=N] / [focus=K] 引用在写入时校验，假引用失败可重试。
"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import ToolError
from g1_harness_tools.common.args import arg_boolean, arg_string

from .state import SECTIONS, SectionDraft, CompactionSessionTools


def _require_draft(session_tools: CompactionSessionTools) -> None:
    """编辑面公共校验：commit 后草稿整体封存，任何再写都失败。"""
    if session_tools.state.committed:
        raise ToolError("drafts are sealed after commit")


def _section_of(args: dict[str, object]) -> str:
    """取并校验 section 参数：必须是九枚举之一。"""
    section = arg_string(args, "section") or ""
    if section not in SECTIONS:
        raise ToolError(f"section must be one of: {', '.join(SECTIONS)}")
    return section


def section(session_tools: CompactionSessionTools, args: dict[str, object]) -> str:
    """写或重写一个结构化 section（后写覆盖整段）。

    text 是 markdown bullet 文本（一行一条，简洁）。文本里的 [seq=N] 与
    [focus=K] 引用逐一校验：seq 必须在压缩范围内且真实存在，focus 必须是
    本会话已声明的焦点 id；有假引用整段失败并指出具体哪个。
    """
    _require_draft(session_tools)
    name = _section_of(args)
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolError(f"section {name} requires non-empty markdown text")
    refs, problem = session_tools.validate_refs(text)
    if problem is not None:
        raise ToolError(problem)
    rewritten = session_tools.state.section_written(name)
    session_tools.state.sections[name] = SectionDraft(section=name, text=text, refs=refs)
    return f"{name} {'rewritten' if rewritten else 'written'} ({len(refs)} refs)"


def drop(session_tools: CompactionSessionTools, args: dict[str, object]) -> str:
    """删除（清空）一个 section：后续可重新写。"""
    _require_draft(session_tools)
    name = _section_of(args)
    if name not in session_tools.state.sections:
        raise ToolError(f"section {name} is not written (nothing to drop)")
    del session_tools.state.sections[name]
    return f"{name} dropped"


def show(session_tools: CompactionSessionTools, args: dict[str, object]) -> str:
    """查看已经组成的上下文内容：compiled 看编译后的定稿；给 section 看该段全文；否则列出全部已写段。

    section 与 compiled 互斥：同时给会报错，避免「以为在看那一段、其实看的是定稿」。
    """
    if arg_boolean(args, "compiled") and arg_string(args, "section") is not None:
        raise ToolError("show takes section or compiled, not both")
    if arg_boolean(args, "compiled"):
        from .commit import compile_sections

        text = compile_sections(session_tools)
        return text if text else "(no sections written yet)"
    name = arg_string(args, "section")
    drafts = session_tools.state.sections
    if name is not None:
        if name not in SECTIONS:
            raise ToolError(f"section must be one of: {', '.join(SECTIONS)}")
        draft = drafts.get(name)
        if draft is None:
            raise ToolError(f"section {name} is not written yet")
        return draft.text
    if not drafts:
        return "(no sections written yet)"
    blocks: list[str] = []
    for section in SECTIONS:
        draft = drafts.get(section)
        if draft is None:
            continue
        blocks.append(f"[{section}] ({len(draft.text.splitlines())} lines)\n{draft.text}")
    return "\n\n".join(blocks)
