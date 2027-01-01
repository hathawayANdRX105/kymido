"""g1_harness_context：压缩检查点、S1–S5 阶段与 compact_if_needed 阶梯。"""

from __future__ import annotations

from g0_core.harness_types.context_options import Options, Thresholds
from g0_core.harness_types.model_contract import ModelCallError, Request, Response
from g0_core.harness_types.record import (
    Assistant,
    Completed,
    Control,
    Input,
    Reasoning,
    Record,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Call as ToolCall
from g0_core.harness_types.tool_contract import Result as ToolResult
from g1_harness_context import (
    add_summary_prefix,
    compact_if_needed,
    estimate_tokens,
    summary_boundary,
    view_plan,
    view_tool_result,
)
from g1_harness_context import stage0_budget, stage0_checkpoint
from g1_harness_context.stage1_budget_reduce import trimmed
from g1_harness_context.stage2_snip import stub
from g1_harness_context.stage3_microcompact import summarize
from g1_harness_context.stage4_context_collapse import collapse
from g1_harness_context.stage5_auto_compact import rewrite
from g1_prompt import registry as prompt_registry


def rec(id_: int, part: object, turn_id: int = 1) -> Record:
    return Record(id=id_, parent_id=None if id_ == 0 else id_ - 1, turn_id=turn_id, part=part)  # type: ignore[arg-type]


class StubModel:
    def __init__(self, reply: str = "summary", fail: str | None = None) -> None:
        self.reply = reply
        self.fail = fail
        self.requests: list[Request] = []

    def request(self, value: Request) -> Response:
        self.requests.append(value)
        if self.fail is not None:
            raise ModelCallError(self.fail)  # type: ignore[arg-type]
        return Response(text=self.reply)


# ---- stage0_budget ----


def test_required_stages_thresholds() -> None:
    """阈值逐级启用，恰好等于阈值不启用，0.99 时五阶段全开。"""
    t = Thresholds()
    assert stage0_budget.required_stages(0.5, t) == []
    assert stage0_budget.required_stages(t.budget_reduce, t) == []
    one = stage0_budget.required_stages(0.61, t)
    assert one == [stage0_budget.Stage.BUDGET_REDUCE]
    all_ = stage0_budget.required_stages(0.99, t)
    assert len(all_) == 5
    assert all_[0] is stage0_budget.Stage.BUDGET_REDUCE
    assert all_[-1] is stage0_budget.Stage.AUTO_COMPACT


def test_view_plan_by_ratio() -> None:
    """按窗口占比决定 S1/S2 是否启用。"""
    history = [rec(1, Assistant("x" * 4000))]
    half = view_plan(history, Options(window_tokens=1600))
    assert half.budget_reduce and not half.snip
    most = view_plan(history, Options(window_tokens=1250))
    assert most.budget_reduce and most.snip
    quiet = view_plan(history, Options(window_tokens=4000))
    assert not quiet.budget_reduce and not quiet.snip


def test_custom_thresholds() -> None:
    """自定义 Thresholds 整体覆盖默认阈值。"""
    t = Thresholds(budget_reduce=0.30, snip=0.40, microcompact=0.50, context_collapse=0.60, auto_compact=0.70)
    stages = stage0_budget.required_stages(0.65, t)
    assert len(stages) == 4
    assert stages[-1] is stage0_budget.Stage.CONTEXT_COLLAPSE


def test_estimate_visible_tokens_skips_before_checkpoint() -> None:
    """估算只计检查点之后的记录与最后一条摘要。"""
    history = [rec(1, Assistant("a" * 4000)), rec(2, Summary(until=1, text="b" * 400))]
    assert stage0_budget.estimate_visible_tokens(history) == 100


def test_estimate_visible_tokens_counts_only_last_summary() -> None:
    """多条摘要时旧摘要被取代，不重复计数。"""
    history = [
        rec(1, Input("x")),
        rec(2, Summary(until=1, text="a" * 400)),
        rec(3, Input("y")),
        rec(4, Summary(until=3, text="b" * 800)),
    ]
    assert stage0_budget.estimate_visible_tokens(history) == 200


def test_estimate_tokens_uses_utf8_bytes() -> None:
    """token 粗估按 UTF-8 字节数 ÷ 4。"""
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("汉") == 3 // 4


# ---- stage0_checkpoint ----


def test_last_summary_returns_last() -> None:
    """last_summary 返回最后一条检查点，没有则返回 None。"""
    history = [rec(1, Input("a")), rec(2, Summary(1, "s1")), rec(3, Input("b")), rec(4, Summary(3, "s2"))]
    last = stage0_checkpoint.last_summary(history)
    assert last is not None and last.until == 3 and last.text == "s2"
    assert stage0_checkpoint.last_summary([rec(1, Input("a"))]) is None


def test_visible_start_filters_by_id_not_position() -> None:
    """可见起点按记录 id 过滤而不是按位置，当前 turn 起点是最后一条 input。"""
    history = [
        rec(1, Input("old")),
        rec(2, Assistant("old reply")),
        rec(3, Input("kept")),
        rec(4, Assistant("kept reply")),
        rec(5, Summary(2, "old summary")),
        rec(6, Input("new")),
    ]
    assert stage0_checkpoint.visible_start(history) == 2
    assert stage0_checkpoint.current_turn_start(history) == 5


def test_cut_for_turns() -> None:
    """S3 切点保留最近 N 个 turn 的第一条 input；不足或空历史返回 None。"""
    history = [
        rec(1, Input("t1")),
        rec(2, Assistant("a1")),
        rec(3, Input("t2")),
        rec(4, Assistant("a2")),
        rec(5, Input("t3")),
        rec(6, Assistant("a3")),
        rec(7, Input("t4")),
    ]
    assert stage0_checkpoint.cut_for_turns(history, 2) == 4
    assert stage0_checkpoint.cut_for_turns([rec(1, Input("only")), rec(2, Assistant("a"))], 2) is None
    assert stage0_checkpoint.cut_for_turns([], 2) is None
    assert stage0_checkpoint.cut_for_turns([rec(1, Assistant("a")), rec(2, TurnEnd(Completed()))], 2) is None


def test_render_for_summary_skips_reasoning_and_truncates() -> None:
    """摘要渲染跳过 reasoning/turn_end，超长条目截断并标记。"""
    history = [rec(1, Input("ask")), rec(2, Reasoning("hidden")), rec(3, Assistant("z" * 5000)), rec(4, TurnEnd(Completed()))]
    text = stage0_checkpoint.render_for_summary(history, 0, len(history))
    assert "user: ask" in text
    assert "hidden" not in text
    assert "[...truncated]" in text


def test_render_for_summary_utf8_boundary() -> None:
    """中文截断落在多字节边界时保持合法 UTF-8。"""
    history = [rec(1, Assistant("汉" * 1000))]
    text = stage0_checkpoint.render_for_summary(history, 0, len(history))
    text.encode("utf-8")  # 合法 UTF-8
    assert "[...truncated]" in text


# ---- S1 ----


def test_trimmed_short_output_unchanged() -> None:
    """S1 对不超过 2000 字符的输出不做裁剪。"""
    assert trimmed("x" * 1000) is None


def test_trimmed_long_output_keeps_head_tail() -> None:
    """S1 裁剪超长输出：保留头 1500 + 尾 300，并标记省略字符数。"""
    output = "a" * 10_000
    result = trimmed(output)
    assert result is not None
    marker = "\n[... truncated 8200 chars ...]\n"
    assert len(result) == 1500 + 300 + len(marker)
    assert result.startswith("a" * 1500)
    assert result.endswith("a" * 300)
    assert "truncated 8200 chars" in result


def test_trimmed_multibyte_boundary() -> None:
    """S1 裁剪多字节文本不切断码点。"""
    output = "汉" * 1000  # 3000 字节
    result = trimmed(output)
    assert result is not None
    result.encode("utf-8")


# ---- S2 ----


def test_snip_stub_for_read() -> None:
    """S2 把 read 的长输出替换成一行 path/bytes/hash stub。"""
    history = [
        rec(1, ToolCallPart(ToolCall("c1", "read", '{"path":"src/main.py"}'))),
        rec(2, ToolResultPart(ToolResult("c1", "x" * 5000, False))),
    ]
    result = stub(history, 1)
    assert result is not None
    assert "path=src/main.py" in result and "bytes=5000" in result and "hash=" in result


def test_snip_skips_short_non_read_and_bad_args() -> None:
    """S2 对短输出、非 read 工具、非法参数都不处理。"""
    big = "x" * 5000
    short = [rec(1, ToolCallPart(ToolCall("c1", "read", '{"path":"a"}'))), rec(2, ToolResultPart(ToolResult("c1", "tiny", False)))]
    assert stub(short, 1) is None
    grep = [rec(1, ToolCallPart(ToolCall("c2", "grep", "{}"))), rec(2, ToolResultPart(ToolResult("c2", big, False)))]
    assert stub(grep, 1) is None
    bad = [rec(1, ToolCallPart(ToolCall("c3", "read", "not json"))), rec(2, ToolResultPart(ToolResult("c3", big, False)))]
    assert stub(bad, 1) is None


def test_snip_reused_call_id_uses_call_before_result() -> None:
    """call_id 复用时 S2 只认结果之前的 tool_call。"""
    history = [
        rec(1, ToolCallPart(ToolCall("call_0", "read", '{"path":"early.txt"}'))),
        rec(2, ToolResultPart(ToolResult("call_0", "x" * 5000, False))),
        rec(3, ToolCallPart(ToolCall("call_0", "read", '{"path":"later.txt"}'))),
    ]
    result = stub(history, 1)
    assert result is not None and "early.txt" in result and "later.txt" not in result


# ---- stage0_view ----


def test_add_summary_prefix_only_when_present() -> None:
    """只有存在检查点时才在消息列表前加一条摘要 user 消息。"""
    messages: list[dict[str, object]] = []
    add_summary_prefix(messages, [])
    assert messages == []
    add_summary_prefix(messages, [rec(1, Input("x")), rec(2, Summary(1, "old"))])
    assert len(messages) == 1 and "[context summary]" in str(messages[0]["content"])


def test_view_tool_result_protects_current_turn() -> None:
    """发送视图不改写当前 turn 的 tool_result，旧 turn 按 S1 截断。"""
    big = "y" * 10_000
    history = [
        rec(1, Input("旧 turn")),
        rec(2, ToolResultPart(ToolResult("c0", big, False))),
        rec(3, Input("当前 turn")),
        rec(4, ToolResultPart(ToolResult("c1", big, False))),
    ]
    plan = stage0_budget.ViewPlan(budget_reduce=True, snip=False)
    old = view_tool_result(history, plan, 1)
    assert old is not None
    assert view_tool_result(history, plan, 3) is None


def test_view_tool_result_no_plan_returns_none() -> None:
    """未启用任何阶段时 view_tool_result 返回 None（用原文）。"""
    history = [rec(1, Input("t")), rec(2, ToolResultPart(ToolResult("c0", "y" * 10_000, False))), rec(3, Input("cur"))]
    assert view_tool_result(history, stage0_budget.ViewPlan(), 1) is None


def test_summary_boundary() -> None:
    """summary_boundary 返回最后检查点的 until，没有时为 None。"""
    assert summary_boundary([]) is None
    assert summary_boundary([rec(1, Input("x")), rec(2, Summary(1, "s"))]) == 1


# ---- S3 ----


def _turn_history() -> list[Record]:
    return [
        rec(1, Input("把 bug 修掉")),
        rec(2, Assistant("先读文件")),
        rec(3, Input("继续")),
        rec(4, Assistant("改好了")),
        rec(5, Input("跑测试")),
        rec(6, Assistant("通过了")),
        rec(7, Input("下一个任务")),
    ]


def test_summarize_earlier_segment() -> None:
    """S3 摘较早片段：until 是切点前一条的 id，保留尾部 turn 不进提示词。"""
    model = StubModel("summary text")
    summary = summarize(model, _turn_history(), 2, Control(), prompts=prompt_registry)
    assert summary is not None
    assert summary.until == 4
    assert summary.text == "summary text"
    prompt = model.requests[0].history[0].part
    assert isinstance(prompt, Input)
    assert "把 bug 修掉" in prompt.text and "跑测试" not in prompt.text


def test_summarize_model_failure_returns_none() -> None:
    """S3 摘要模型调用 Failed 时返回 None，不写检查点。"""
    model = StubModel(fail="Failed")
    assert summarize(model, _turn_history(), 2, Control(), prompts=prompt_registry) is None


def test_summarize_too_few_turns() -> None:
    """S3 可压缩内容不足（turn 太少）时返回 None。"""
    model = StubModel()
    assert summarize(model, [rec(1, Input("只有一轮")), rec(2, Assistant("好"))], 2, Control(), prompts=prompt_registry) is None


def test_summarize_second_time_includes_previous_summary() -> None:
    """S3 第二次摘要把上一检查点文本带进提示词，摘要链不断。"""
    model = StubModel("merged summary")
    history = [
        rec(1, Input("t1")),
        rec(2, Assistant("a1")),
        rec(3, TurnEnd(Completed())),
        rec(4, Input("t2")),
        rec(5, Assistant("a2")),
        rec(6, TurnEnd(Completed())),
        rec(7, Input("t3")),
        rec(8, Assistant("a3")),
        rec(9, TurnEnd(Completed())),
        rec(10, Summary(6, "FIRST-SUMMARY")),
        rec(11, Input("t4")),
        rec(12, Assistant("a4")),
        rec(13, TurnEnd(Completed())),
        rec(14, Input("t5")),
        rec(15, Assistant("a5")),
        rec(16, TurnEnd(Completed())),
    ]
    summary = summarize(model, history, 2, Control(), prompts=prompt_registry)
    assert summary is not None
    prompt = model.requests[0].history[0].part
    assert isinstance(prompt, Input) and "FIRST-SUMMARY" in prompt.text


# ---- S4 ----


def test_collapse_dedup_and_update_bytes() -> None:
    """S4 按路径去重文件清单，重复读取只更新字节数、摘录取第一次。"""
    history = [
        rec(1, ToolCallPart(ToolCall("c1", "read", '{"path":"a.py"}'))),
        rec(2, ToolResultPart(ToolResult("c1", "content a v1", False))),
        rec(3, ToolCallPart(ToolCall("c2", "read", '{"path":"a.py"}'))),
        rec(4, ToolResultPart(ToolResult("c2", "content a v2 longer", False))),
        rec(5, ToolCallPart(ToolCall("c3", "read", '{"path":"b.py"}'))),
        rec(6, ToolResultPart(ToolResult("c3", "content b", False))),
    ]
    summary = collapse(history)
    assert summary is not None
    assert summary.until == 6
    assert "a.py (19 bytes)" in summary.text and "b.py (9 bytes)" in summary.text
    assert "content a v1" in summary.text
    assert summary.text.count("a.py (") == 1


def test_collapse_no_reads_returns_none() -> None:
    """S4 没有 read 记录时返回 None。"""
    assert collapse([rec(1, Input("hi")), rec(2, Assistant("hello"))]) is None


def test_collapse_is_deterministic() -> None:
    """S4 同输入产出同文本（确定性输出）。"""
    history = [
        rec(1, ToolCallPart(ToolCall("c1", "read", '{"path":"x"}'))),
        rec(2, ToolResultPart(ToolResult("c1", "xx", False))),
    ]
    first = collapse(history)
    second = collapse(history)
    assert first is not None and second is not None and first.text == second.text


def test_collapse_keeps_previous_summary() -> None:
    """S4 折叠时并入前序检查点文本，不丢事实。"""
    history = [
        rec(1, Input("旧内容")),
        rec(2, Summary(1, "关键事实 ORANGE-42")),
        rec(3, ToolCallPart(ToolCall("c1", "read", '{"path":"a.py"}'))),
        rec(4, ToolResultPart(ToolResult("c1", "file a", False))),
        rec(5, Input("继续")),
    ]
    summary = collapse(history)
    assert summary is not None and "[previous summary]" in summary.text and "ORANGE-42" in summary.text


def test_collapse_keeps_user_dialogue() -> None:
    """S4 保留被折叠区间里的用户指令与助手结论。"""
    history = [
        rec(1, Input("请把部署配置改好")),
        rec(2, ToolCallPart(ToolCall("c1", "read", '{"path":"a.py"}'))),
        rec(3, ToolResultPart(ToolResult("c1", "file a", False))),
        rec(4, Assistant("配置已改好")),
        rec(5, TurnEnd(Completed())),
    ]
    summary = collapse(history)
    assert summary is not None
    assert "请把部署配置改好" in summary.text and "配置已改好" in summary.text and "File inventory" in summary.text


# ---- S5 ----


def test_rewrite_whole_history() -> None:
    """S5 把可见历史整体改写成交接检查点，until 是最后一条 id。"""
    model = StubModel("handoff summary")
    history = [
        rec(1, Input("任务")),
        rec(2, Assistant("进展")),
        rec(3, Summary(1, "旧摘要")),
        rec(4, Input("继续推进")),
    ]
    summary = rewrite(model, history, Control(), prompts=prompt_registry)
    assert summary is not None and summary.until == 4 and summary.text == "handoff summary"


def test_rewrite_failure_and_empty() -> None:
    """S5 模型失败或没有可见内容时返回 None。"""
    history = [rec(1, Input("任务")), rec(2, Assistant("进展"))]
    assert rewrite(StubModel(fail="Failed"), history, Control(), prompts=prompt_registry) is None
    assert rewrite(StubModel("x"), [], Control(), prompts=prompt_registry) is None


# ---- compact_if_needed ----


class _Agent:
    def __init__(self) -> None:
        self.records: list[Record] = []
        self.next_id = 1

    def append(self, turn_id: int, part: object) -> None:
        parent = None if not self.records else self.records[-1].id
        self.records.append(Record(id=self.next_id, parent_id=parent, turn_id=turn_id, part=part))  # type: ignore[arg-type]
        self.next_id += 1


def _run_compact(agent: _Agent, model: StubModel, turn_id: int, incoming: int, options: Options) -> bool:
    return compact_if_needed(model, agent.records, turn_id, incoming, options, Control(), agent.append, prompts=prompt_registry)


def test_compact_if_needed_writes_s3_summary() -> None:
    """compact_if_needed 超阈值时写入 S3 检查点并返回 True。"""
    agent = _Agent()
    for turn in (1, 2, 3):
        agent.append(turn, Input("x" * 1000))
        agent.append(turn, Assistant("x" * 1000))
        agent.append(turn, TurnEnd(Completed()))
    model = StubModel("compacted summary")
    assert _run_compact(agent, model, 4, 0, Options(window_tokens=1200))
    last = agent.records[-1]
    assert isinstance(last.part, Summary) and last.part.until == 3 and last.part.text == "compacted summary"


def test_compact_if_needed_below_threshold_noop() -> None:
    """未超阈值时直接返回 False，不写任何记录。"""
    agent = _Agent()
    agent.append(1, Input("短对话"))
    agent.append(1, Assistant("好"))
    before = len(agent.records)
    assert not _run_compact(agent, StubModel("unused"), 2, 0, Options(window_tokens=128_000))
    assert len(agent.records) == before


def test_compact_if_needed_counts_incoming_tokens() -> None:
    """待发送 input 的 token 计入触发占比。"""
    agent = _Agent()
    for turn in (1, 2, 3):
        agent.append(turn, Input("h" * 400))
        agent.append(turn, Assistant("ok"))
        agent.append(turn, TurnEnd(Completed()))
    assert _run_compact(agent, StubModel("s"), 4, 800, Options(window_tokens=1000))


def test_compact_if_needed_bounded_when_incoming_alone_exceeds() -> None:
    """incoming 单独超阈值时阶梯有界，不会无限调用模型。"""
    agent = _Agent()
    for turn in (1, 2, 3):
        agent.append(turn, Input(f"t{turn}"))
        agent.append(turn, Assistant(f"a{turn}"))
        agent.append(turn, TurnEnd(Completed()))
    model = StubModel("s")
    _run_compact(agent, model, 4, 1000, Options(window_tokens=1000))
    assert len(model.requests) <= 3


def test_compact_s4_zero_model_keeps_dialogue_and_inventory() -> None:
    """S4 是零模型阶段：不调用模型，清单保留对话指令与文件路径。"""
    agent = _Agent()
    agent.append(1, Input("读两个文件"))
    agent.append(1, ToolCallPart(ToolCall("r1", "read", '{"path":"a.txt"}')))
    agent.append(1, ToolResultPart(ToolResult("r1", "x" * 30_000, False)))
    agent.append(1, ToolCallPart(ToolCall("r2", "read", '{"path":"b.txt"}')))
    agent.append(1, ToolResultPart(ToolResult("r2", "y" * 30_000, False)))
    agent.append(1, TurnEnd(Completed()))
    agent.append(2, Input("z" * 20_000))
    agent.append(2, Assistant("好的"))
    agent.append(2, TurnEnd(Completed()))
    model = StubModel()
    assert _run_compact(agent, model, 3, 0, Options(window_tokens=20_000))
    assert model.requests == []
    last = agent.records[-1]
    assert isinstance(last.part, Summary)
    assert "File inventory" in last.part.text and "读两个文件" in last.part.text
    assert "a.txt" in last.part.text and "b.txt" in last.part.text
