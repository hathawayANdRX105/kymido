"""内部压缩会话（compaction_session + context 单工具 v2）的测试。

覆盖：`context` 三动作（section / drop / commit）的编排语义（九 section 枚举、
后写覆盖、drop 后可重写、假 [seq=N]/[focus=K] 拒绝且可修复、objective 缺失
拒 commit、定稿编译为纯文本干净上下文（无 markdown 标题/索引块/引用标记））、
未知 action 拒绝、轮数耗尽放弃、成功路径产物、渲染的 [seq=N] 前缀、转录带回。
"""

import json

import pytest

from g0_core.harness_types.model_contract import ModelCallError, Request, Response
from g0_core.harness_types.record import Assistant, Control, Input, Record, ToolResultPart
from g0_core.harness_types.tool_contract import Call
from g1_harness_tools.context.state import CompactionSessionTools, CompactionState, DeclaredSegment, SectionDraft
from g1_harness_tools.context.tools import build_inner_tools
from g1_harness_tools.context.tool import CONTEXT_NAME, INNER_TOOL_NAMES
from g2_harness_runtime import compaction_session
from g1_harness_context.stage0_checkpoint import render_for_summary_anchored
from g1_prompt import registry as prompt_registry


class _ScriptModel:
    """按脚本返回响应的桩模型；记录请求。"""
    name = "script"

    def __init__(self, steps: list[Response]) -> None:
        self.steps = list(steps)
        self.index = 0
        self.requests: list[Request] = []

    def request(self, value: Request) -> Response:
        """按脚本出牌；脚本耗尽抛 Failed。"""
        self.requests.append(value)
        if self.index >= len(self.steps):
            raise ModelCallError("Failed")
        step = self.steps[self.index]
        self.index += 1
        return step


def _call(action: str, **args: object) -> Call:
    """构造一次 context 工具调用：整数按数字写 JSON。"""
    return Call(id="c", name=CONTEXT_NAME, arguments=json.dumps({"action": action, **args}))


def _history() -> list[Record]:
    """6 条 Input/Assistant 交替的历史：seq 1..6。"""
    records: list[Record] = []
    for i in range(1, 7):
        part = Input(f"in {i}") if i % 2 == 1 else Assistant(f"out {i}")
        records.append(Record(id=i, parent_id=None if i == 1 else i - 1, turn_id=(i + 1) // 2, part=part))
    return records


def _tool(declared: tuple[DeclaredSegment, ...] = ()) -> object:
    """一个挂在 6 条历史上界的 context 工具。"""
    focus_ids = tuple(sorted({d.focus_id for d in declared if d.focus_id is not None}))
    (tool,) = build_inner_tools(CompactionSessionTools(CompactionState(), _history(), 6, declared, focus_ids), prompts=prompt_registry)
    return tool


def test_section_write_rewrite_and_drop() -> None:
    """section 写/重写（后写覆盖整段）/drop/重写；未知 section 拒绝；空 text 拒绝。"""
    tool = _tool()
    env = None
    session_tools = tool._session_tools  # type: ignore[attr-defined]
    result = tool.invoke(_call("write", section="objective", text="build the thing"), env)  # type: ignore[attr-defined]
    assert result.failed is False and "written" in result.output
    rewrite = tool.invoke(_call("write", section="objective", text="build the thing v2"), env)  # type: ignore[attr-defined]
    assert rewrite.failed is False and "rewritten" in rewrite.output
    assert session_tools.state.sections["objective"].text == "build the thing v2"
    assert tool.invoke(_call("write", section="completed", text="- did a"), env).failed is False  # type: ignore[attr-defined]
    assert tool.invoke(_call("drop", section="completed"), env).failed is False  # type: ignore[attr-defined]
    assert "completed" not in session_tools.state.sections
    # drop 后可重新写。
    assert tool.invoke(_call("write", section="completed", text="- did b"), env).failed is False  # type: ignore[attr-defined]
    # drop 未写的 section 报错。
    result = tool.invoke(_call("drop", section="decisions"), env)  # type: ignore[attr-defined]
    assert result.failed and "nothing to drop" in result.output
    # 未知 section 与空 text 拒绝。
    result = tool.invoke(_call("write", section="nope", text="x"), env)  # type: ignore[attr-defined]
    assert result.failed and "section must be one of" in result.output
    result = tool.invoke(_call("write", section="objective", text="  "), env)  # type: ignore[attr-defined]
    assert result.failed and "non-empty" in result.output


def test_show_lists_written_sections_and_one_section() -> None:
    """show：查看已组成的上下文内容——不给 section 列全部已写段；给 section 返回该段全文。"""
    tool = _tool()
    env = None
    assert "no sections written" in tool.invoke(_call("show"), env).output  # type: ignore[attr-defined]
    assert tool.invoke(_call("write", section="objective", text="fix the bug"), env).failed is False  # type: ignore[attr-defined]
    assert tool.invoke(_call("write", section="completed", text="- read a.py"), env).failed is False  # type: ignore[attr-defined]
    everything = tool.invoke(_call("show"), env)  # type: ignore[attr-defined]
    assert everything.failed is False
    assert "[objective]" in everything.output and "fix the bug" in everything.output
    assert "[completed]" in everything.output and "- read a.py" in everything.output
    one = tool.invoke(_call("show", section="objective"), env)  # type: ignore[attr-defined]
    assert one.failed is False and one.output == "fix the bug"
    missing = tool.invoke(_call("show", section="decisions"), env)  # type: ignore[attr-defined]
    assert missing.failed and "not written yet" in missing.output


def test_show_compiled_returns_final_clean_text() -> None:
    """show(compiled=true)：返回编译后的定稿文本（引用已剥掉、去掉 markdown 噪音）。"""
    tool = _tool()
    env = None
    assert tool.invoke(_call("show", compiled=True), env).output == "(no sections written yet)"  # type: ignore[attr-defined]
    assert tool.invoke(_call("write", section="objective", text="fix the bug [seq=2]"), env).failed is False  # type: ignore[attr-defined]
    compiled = tool.invoke(_call("show", compiled=True), env)  # type: ignore[attr-defined]
    assert compiled.failed is False and compiled.output == "Objective\nfix the bug"
    raw = tool.invoke(_call("show", section="objective"), env)  # type: ignore[attr-defined]
    assert raw.output == "fix the bug [seq=2]"


def test_section_seq_and_focus_ref_validation() -> None:
    """假 [seq=N] / [focus=K] 整段拒绝并指出具体哪个；修复后通过可 commit。"""
    tool = _tool(declared=(DeclaredSegment(from_seq=1, to_seq=3, note="refactor config", focus_id=1),))
    env = None
    # 假 seq：超出范围。
    result = tool.invoke(_call("write", section="completed", text="- did [seq=99]"), env)  # type: ignore[attr-defined]
    assert result.failed and "seq 99" in result.output and "not in compactable range" in result.output
    # 假 seq：范围内但不存在（seq 5 是 Assistant out 5，历史里没有 seq 5.5；
    # 用范围内 hole —— 6 条历史 seq 1..6 无洞，改用 0：0 不存在）。
    result = tool.invoke(_call("write", section="completed", text="- did [seq=0]"), env)  # type: ignore[attr-defined]
    assert result.failed and "seq 0 does not exist" in result.output
    # 失败不留草稿。
    assert "completed" not in tool._session_tools.state.sections  # type: ignore[attr-defined]
    # 真 seq 通过，refs 记录下来。
    result = tool.invoke(_call("write", section="completed", text="- did [seq=2] and [seq=4]"), env)  # type: ignore[attr-defined]
    assert result.failed is False and "2 refs" in result.output
    # 假 focus：未声明的 id。
    result = tool.invoke(_call("write", section="decisions", text="- kept [focus=2]"), env)  # type: ignore[attr-defined]
    assert result.failed and "focus 2 does not exist" in result.output
    # 真 focus 通过。
    assert tool.invoke(_call("write", section="decisions", text="- kept [focus=1]"), env).failed is False  # type: ignore[attr-defined]


def test_commit_requires_objective_and_clean_round_then_compiles_plain_text() -> None:
    """commit：无 objective 拒绝；定稿编译成纯文本段落（无 markdown 标题、无索引块、
    无引用标记）；引用标记与 markdown 标题在编译时清掉。"""
    tool = _tool(declared=(DeclaredSegment(from_seq=1, to_seq=3, note="focus[active] refactor config | intro", focus_id=1),))
    env = None
    session_tools = tool._session_tools  # type: ignore[attr-defined]
    # 无 objective 直接 commit：拒绝。
    result = tool.invoke(_call("commit"), env)  # type: ignore[attr-defined]
    assert result.failed and "commit requires the objective section" in result.output
    assert tool.invoke(_call("write", section="objective", text="refactor config loading"), env).failed is False  # type: ignore[attr-defined]
    assert tool.invoke(_call("write", section="completed", text="- moved loader [seq=2]"), env).failed is False  # type: ignore[attr-defined]
    assert tool.invoke(_call("write", section="active", text="# heading noise\n- wire tests [seq=4]\n"), env).failed is False  # type: ignore[attr-defined]
    result = tool.invoke(_call("commit"), env)  # type: ignore[attr-defined]
    assert result.failed is False, result.output
    # commit 后封存：再写失败。
    result = tool.invoke(_call("write", section="decisions", text="x"), env)  # type: ignore[attr-defined]
    assert result.failed and "sealed" in result.output
    # 定稿编译（编排器在 commit 后调 compile_sections）：纯文本段落。
    from g1_harness_tools.context.commit import clean_section_text, compile_sections

    text = compile_sections(session_tools)
    assert text.startswith("Objective\nrefactor config loading")
    assert "\n\nCompleted\n- moved loader\n\nActive\n- wire tests" in text
    # Blocked 未写：整段省略。
    assert "Blocked" not in text
    # 没有格式噪音：无 markdown 标题、无引用标记、无索引块。
    assert "##" not in text and "heading noise" not in text
    assert "[seq=" not in text and "[focus=" not in text
    assert "Focus Index" not in text and "__" not in text
    assert clean_section_text("# t\n- a [seq=1] [focus=2]  \n\n\n- b\n") == "- a\n\n- b"


def test_section_accepts_comma_refs_and_strips_them() -> None:
    """合并引用写法 [seq=1,2] / [focus=1,2] 逐个数校验；定稿里照样清掉。"""
    from g1_harness_tools.context.commit import compile_sections

    tool = _tool(declared=(DeclaredSegment(from_seq=1, to_seq=3, note="f", focus_id=1),))
    ok = tool.invoke(_call("write", section="objective", text="- 读了两个条目 [seq=1,2] [focus=1]"), None)  # type: ignore[attr-defined]
    assert ok.failed is False and "3 refs" in ok.output
    bad = tool.invoke(_call("write", section="objective", text="- 假引用 [seq=1,99]"), None)  # type: ignore[attr-defined]
    assert bad.failed and "seq 99" in bad.output
    ok = tool.invoke(_call("write", section="objective", text="- 读了两个条目 [seq=1,2] [focus=1]"), None)  # type: ignore[attr-defined]
    assert ok.failed is False
    text = compile_sections(tool._session_tools)  # type: ignore[attr-defined]
    assert "[seq=" not in text and "[focus=" not in text
    assert text == "Objective\n- 读了两个条目"


def test_section_accepts_range_refs_and_strips_them() -> None:
    """区间引用写法 [seq=1-3] / [seq=1..3] 展开逐个数校验；定稿里照样清掉。"""
    from g1_harness_tools.context.commit import compile_sections
    from g1_harness_tools.context.state import expand_ref_numbers

    assert expand_ref_numbers("1-3") == [1, 2, 3]
    assert expand_ref_numbers("1..2,4") == [1, 2, 4]
    assert expand_ref_numbers("3-1") is None  # 倒序非法
    assert expand_ref_numbers("1-99999") is None  # 过大非法
    tool = _tool(declared=(DeclaredSegment(from_seq=1, to_seq=3, note="f", focus_id=1),))
    ok = tool.invoke(_call("write", section="objective", text="- 读了 [seq=1-3] [seq=2..4] [focus=1]"), None)  # type: ignore[attr-defined]
    assert ok.failed is False and "5 refs" in ok.output
    bad = tool.invoke(_call("write", section="objective", text="- 假引用 [seq=5-8]"), None)  # type: ignore[attr-defined]
    assert bad.failed and "seq 7" in bad.output
    ok = tool.invoke(_call("write", section="objective", text="- 读了 [seq=1-3]"), None)  # type: ignore[attr-defined]
    assert ok.failed is False
    text = compile_sections(tool._session_tools)  # type: ignore[attr-defined]
    assert "[seq=" not in text and text == "Objective\n- 读了"


def test_render_for_summary_anchored_prefixes_real_seq() -> None:
    """渲染每行带 [seq=N] 前缀，N 是真实记录 id；不参与摘要的记录被跳过。"""
    history = _history()
    rendered = render_for_summary_anchored(history, 0, 6)
    assert "[seq=1] user: in 1" in rendered
    assert "[seq=6] assistant: out 6" in rendered
    assert rendered.index("[seq=1]") < rendered.index("[seq=2]")


def test_compaction_session_success_path_produces_outcome() -> None:
    """成功路径：模型编排 sections 并 commit，产物含定稿 markdown 与 sections。"""
    history = _history()
    steps = [
        Response("writing", tool_calls=(
            _call("write", section="objective", text="summarize the session"),
            _call("write", section="completed", text="- user asked [seq=2]"),
        )),
        Response("committing", tool_calls=(_call("commit"),)),
    ]
    model = _ScriptModel(steps)
    outcome = compaction_session.run(model, history, 0, 6, 6, "instr", Control())
    assert outcome is not None
    assert outcome.summary.until == 6
    assert outcome.summary.text.startswith("Objective\nsummarize the session")
    assert "##" not in outcome.summary.text and "Focus Index" not in outcome.summary.text
    assert ("completed", "- user asked [seq=2]", (("seq", 2),)) in outcome.sections
    # 内部会话首条请求只带 context 一个工具，与白名单一致。
    first = model.requests[0]
    assert [tool.name for tool in first.tools] == list(INNER_TOOL_NAMES) == [CONTEXT_NAME]
    assert "[seq=1] user: in 1" in first.history[0].part.text


def test_compaction_session_gives_up_when_rounds_exhausted() -> None:
    """模型从不 commit：轮数耗尽返回 None，主历史不受影响。"""
    history = _history()
    steps = [Response("chat only") for _ in range(3)]
    model = _ScriptModel(steps)
    outcome = compaction_session.run(model, history, 0, 6, 6, "instr", Control(), max_rounds=3)
    assert outcome is None
    assert len(model.requests) == 3


def test_commit_refused_when_final_round_dirty_then_accepted_after_fix() -> None:
    """commit 语义：本轮仍有失败时 commit 被拒（failed 结果回给模型，会话继续）；
    模型换正确写法后重新 commit 成功；先前轮的失败不毒化。失败的 section
    不留草稿，修复不需要 drop。"""
    history = _history()
    steps = [
        Response("try", tool_calls=(
            _call("write", section="objective", text="s"),
            _call("write", section="completed", text="- did [seq=99]"),
            _call("commit"),  # 同轮失败后 commit：工具拒绝并写明原因，会话继续
        )),
        Response("fix", tool_calls=(
            _call("write", section="completed", text="- did [seq=2]"),
            _call("commit"),  # 修复后 commit：本轮干净，放行
        )),
    ]
    model = _ScriptModel(steps)
    outcome = compaction_session.run(model, history, 0, 6, 6, "instr", Control())
    assert outcome is not None
    assert ("completed", "- did [seq=2]", (("seq", 2),)) in outcome.sections
    # 第 1 轮的 section 失败与被拒的 commit 都在转录里（含每次失败）。
    failed_results = [record.part.result for record in outcome.records if isinstance(record.part, ToolResultPart) and record.part.result.failed]
    assert len(failed_results) == 2
    assert any("fix them first" in result.output for result in failed_results)


def test_compaction_session_model_failure_returns_none() -> None:
    """模型 Failed 上游错误返回 None（不阻塞对话）；Cancelled 上抛。"""
    history = _history()

    class _FailModel:
        name = "fail"

        def request(self, value: Request) -> Response:
            """总是失败。"""
            raise ModelCallError("Failed")

    assert compaction_session.run(_FailModel(), history, 0, 6, 6, "instr", Control()) is None

    class _CancelModel(_FailModel):
        name = "cancel"

        def request(self, value: Request) -> Response:
            """总是取消。"""
            raise ModelCallError("Cancelled")

    with pytest.raises(ModelCallError) as excinfo:
        compaction_session.run(_CancelModel(), history, 0, 6, 6, "instr", Control())
    assert excinfo.value.kind == "Cancelled"


def test_prior_round_failures_do_not_poison_commit() -> None:
    """先前轮的失败（未知工具、假 seq）只要已重试成功，不毒化最终 commit。"""
    history = _history()
    steps = [
        Response("try", tool_calls=(_call("read", path="x"),)),
        Response("write", tool_calls=(
            _call("write", section="objective", text="s"),
            _call("commit"),
        )),
    ]
    model = _ScriptModel(steps)
    outcome = compaction_session.run(model, history, 0, 6, 6, "instr", Control())
    assert outcome is not None
    assert outcome.summary.text.startswith("Objective\ns")


def test_rounds_exhausted_hands_back_transcript() -> None:
    """轮数耗尽返回 None：transcript_out 仍带全部 Record（失败会话留痕）。"""
    history = _history()
    steps = [Response("chat only") for _ in range(2)]
    model = _ScriptModel(steps)
    transcript: list[Record] = []
    outcome = compaction_session.run(model, history, 0, 6, 6, "instr", Control(), max_rounds=2, transcript_out=transcript)
    assert outcome is None
    # 每轮 1 条 assistant；无工具调用无 tool_call/tool_result。
    assert len(transcript) == 2
    assert all(isinstance(record.part, Assistant) for record in transcript)


def test_inner_prompt_lists_declared_focus_ids() -> None:
    """prompt 的已声明段说明带 focus id 与 seq 区间（[focus=K] 引用的索引）。"""
    from g2_harness_runtime.compaction_session import _inner_prompt

    declared = (
        DeclaredSegment(from_seq=1, to_seq=2, note="main goal"),
        DeclaredSegment(from_seq=1, to_seq=3, note="focus[active] 重构配置读取 | intro", focus_id=1),
        DeclaredSegment(from_seq=4, to_seq=5, note="focus[cancelled] old path", focus_id=2),
    )
    prompt = _inner_prompt("rendered", "instr", declared)
    assert "- focus #1 focus[active] 重构配置读取 | intro — seq [1,3)" in prompt
    assert "- focus #2 focus[cancelled] old path — seq [4,5)" in prompt
    assert "- main goal — seq [1,2)" in prompt


def test_commit_error_names_write_action_and_show_is_exclusive() -> None:
    """commit 报错文本写 action=write（不是旧的 section）；show 同时给 section 与 compiled 报错。"""
    tool = _tool()
    env = None
    result = tool.invoke(_call("commit"), env)  # type: ignore[attr-defined]
    assert result.failed and "action=write" in result.output and "action=section" not in result.output
    assert tool.invoke(_call("write", section="objective", text="x"), env).failed is False  # type: ignore[attr-defined]
    both = tool.invoke(_call("show", section="objective", compiled=True), env)  # type: ignore[attr-defined]
    assert both.failed and "not both" in both.output
