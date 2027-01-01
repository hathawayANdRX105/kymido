"""turn 内压缩（compact_in_turn）与跨压缩续写（prior handoff）的测试。"""

from g0_core.harness_types.context_options import Options, Thresholds
from g0_core.harness_types.record import Assistant, Control, Input, Record, Summary, ToolResultPart
from g1_harness_context import compact_in_turn
from g1_harness_context.stage0_checkpoint import cut_for_tokens
from g1_prompt import registry as prompt_registry


class _ToyModel:
    """记录请求并返回固定文本的桩模型。"""
    name = "toy"

    def __init__(self, text: str = "handoff") -> None:
        self.text = text
        self.requests = []

    def request(self, value):
        """记录请求，返回固定摘要文本。"""
        from g0_core.harness_types.model_contract import Response

        self.requests.append(value)
        return Response(self.text)


def _long_turn(count: int, size: int = 800) -> list[Record]:
    """单 turn 长循环：一条 Input + 多组 tool_call / tool_result。"""
    records = [Record(id=1, parent_id=None, turn_id=1, part=Input("task"))]
    for i in range(2, count + 2):
        records.append(Record(id=i, parent_id=i - 1, turn_id=1, part=ToolResultPart(result=__import__("g0_core.harness_types.tool_contract", fromlist=["Result"]).Result(f"c{i}", "x" * size, False))))
    return records


def test_cut_for_tokens_keeps_tail_within_budget() -> None:
    """切点：从可见末尾往回累到 keep_tokens；切点必须大于 0 且小于末尾。"""
    history = _long_turn(10)  # 11 条；每条 tool_result ~800 字符 -> ~200 token
    cut = cut_for_tokens(history, 400)
    assert cut is not None and 0 < cut < len(history)
    # 尾部（cut 之后）的 token 约在预算内，切掉的头部非空。
    assert cut >= len(history) - 3


def test_compact_in_turn_noop_below_threshold() -> None:
    """占比不到阈值：不压缩。"""
    history = _long_turn(3)
    options = Options(window_tokens=1_000_000)
    model = _ToyModel()
    assert compact_in_turn(model, history, 1, options, Control(), lambda t, p: None, prompts=prompt_registry) is False
    assert model.requests == []


def test_compact_in_turn_writes_summary_after_tool_results() -> None:
    """超阈值且最后一个检查点之后有工具结果：写一条 Summary，切点在 turn 内部。"""
    history = _long_turn(20, size=2000)
    options = Options(window_tokens=2000, in_turn_keep_tokens=500, thresholds=Thresholds(budget_reduce=0.5, snip=0.6, microcompact=0.7, context_collapse=0.8, auto_compact=0.9))
    model = _ToyModel("handoff text")
    appended = []
    ok = compact_in_turn(model, history + [Record(id=len(history) + 1, parent_id=len(history), turn_id=1, part=Assistant("note"))], 1, options, Control(), lambda t, p: appended.append(p), prompts=prompt_registry)
    assert ok is True and len(appended) == 1 and isinstance(appended[0], Summary)
    # until 是切点前最后一条记录的 id（小于最后一条记录 id = turn 内切点）。
    # 切点落在 turn 内部：until 小于最后一条记录的 id（22）。
    assert appended[0].until < len(history) + 1
    assert model.requests and len(model.requests) == 1


def test_compact_in_turn_skips_when_no_new_work_after_last_summary() -> None:
    """最后一个检查点之后没有工具结果（刚压过，没新工作）：不重复压。"""
    history = _long_turn(5, size=2000)
    history.append(Record(id=len(history) + 1, parent_id=len(history), turn_id=1, part=Summary(until=5, text="old handoff")))
    options = Options(window_tokens=200, in_turn_keep_tokens=100, thresholds=Thresholds(budget_reduce=0.5, snip=0.6, microcompact=0.7, context_collapse=0.8, auto_compact=0.9))
    model = _ToyModel()
    assert compact_in_turn(model, history, 1, options, Control(), lambda t, p: None, prompts=prompt_registry) is False
    assert model.requests == []


def test_inner_prompt_carries_prior_handoff() -> None:
    """prior handoff：上一份检查点的定稿进内部会话 prompt（跨压缩续写，目标不丢）。"""
    from g2_harness_runtime.compaction_session import _inner_prompt

    prompt = _inner_prompt("rendered", "instr", (), prior="Objective\nFix the session window processor")
    assert "PRIOR HANDOFF CONTEXT" in prompt
    assert "Fix the session window processor" in prompt
    # 没有 prior：没有该块。
    assert "PRIOR HANDOFF CONTEXT" not in _inner_prompt("rendered", "instr", ())
