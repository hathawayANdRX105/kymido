"""内部压缩会话轮数自适应的测试：Options.max_session_rounds 与 _session_floor。"""

from g0_core.harness_types.context_options import Options
from g0_core.harness_types.model_contract import Request, Response
from g0_core.harness_types.record import Assistant, Control, Input, Record
from g1_harness_context import compact_if_needed
from g1_harness_context.compaction import _session_floor
from g2_harness_runtime import compaction_session


def _history(count: int) -> list[Record]:
    """count 条 Input/Assistant 交替的历史：seq 1..count。"""
    records: list[Record] = []
    for i in range(1, count + 1):
        part = Input(f"in {i}") if i % 2 == 1 else Assistant(f"out {i}")
        records.append(Record(id=i, parent_id=None if i == 1 else i - 1, turn_id=(i + 1) // 2, part=part))
    return records


def _session_floor_value(options: Options, entries: int) -> int:
    """按 compaction 的自适应规则计算本区间轮数：max(options 默认, entries // 64)。"""
    return max(options.max_session_rounds, _session_floor(entries))


def test_session_floor_defaults_and_scales() -> None:
    """默认 12；长区间按条目数 // 64 抬升下限。"""
    options = Options()
    assert options.max_session_rounds == 12
    # 小区间：用默认 12。
    assert _session_floor_value(options, 6) == 12
    assert _session_floor_value(options, 768) == 12
    # 长区间：896 // 64 = 14 > 12。
    assert _session_floor_value(options, 896) == 14
    assert _session_floor_value(options, 6400) == 100
    # floor 函数本身：max(12, n // 64)。
    assert _session_floor(1) == 12
    assert _session_floor(896) == 14


def test_options_max_session_rounds_is_configurable() -> None:
    """max_session_rounds 可配置；与 keep_tail_turns 并列。"""
    options = Options(window_tokens=1000, keep_tail_turns=3, max_session_rounds=20)
    assert options.max_session_rounds == 20 and options.keep_tail_turns == 3
    # 配置值高于 floor 时用配置值。
    assert max(options.max_session_rounds, _session_floor(896)) == 20


class _CountingModel:
    """按脚本返回响应的桩模型；记录请求次数。"""
    name = "counting"

    def __init__(self, rounds: int) -> None:
        self.rounds = rounds
        self.called = 0

    def request(self, value: Request) -> Response:
        """每轮返回一个无工具调用的响应，直到脚本耗尽抛 Failed。"""
        from g0_core.harness_types.model_contract import ModelCallError

        self.called += 1
        if self.called > self.rounds:
            raise ModelCallError("Failed")
        return Response(f"round {self.called}")


def test_compaction_session_respects_max_rounds_override() -> None:
    """run 的 max_rounds 参数覆盖默认值：恰好跑满 max_rounds 次请求。"""
    history = _history(6)
    model = _CountingModel(5)
    outcome = compaction_session.run(model, history, 0, 6, 6, "instr", Control(), max_rounds=5)
    # 5 轮无 commit：放弃返回 None，但请求数恰为 5（上限生效）。
    assert outcome is None
    assert model.called == 5
