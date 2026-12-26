"""goal 注册进默认工具集与压缩衔接（声明优先）的测试。"""

import pytest

from g0_core.harness_types.record import Assistant, Control, Input, Record, TurnEnd, Completed
from g0_core.harness_types.tool_contract import Call, Env
from g1_harness_context import compact_if_needed, last_summary
from g1_harness_storage import Storage
from g1_harness_tools.goal_tool import GoalTool
from g2_harness_runtime.scheduler import build_default_toolset_spec


class _OneShotSummaryModel:
    """单发摘要模型：第一次请求返回摘要文本，之后抛 Failed。"""
    name = "summary"

    def __init__(self, text: str) -> None:
        self.text = text
        self.called = 0

    def request(self, value):
        """第一次返回摘要；之后失败。"""
        self.called += 1
        if self.called > 1:
            from g0_core.harness_types.model_contract import ModelCallError

            raise ModelCallError("Failed")
        from g0_core.harness_types.model_contract import Response

        return Response(self.text)


@pytest.fixture
def storage(tmp_path):
    """临时目录里的独立库。"""
    s = Storage.open(str(tmp_path / "sessions.db"))
    yield s
    s.close()


def _seed_history(storage: Storage, agent_id: int, count: int) -> None:
    """写入 count 条 Input/Assistant 交替的记录，产生 seq 1..count。"""
    records: list[Record] = []
    for i in range(1, count + 1):
        part = Input(f"in {i}") if i % 2 == 1 else Assistant(f"out {i}")
        records.append(Record(id=i, parent_id=None if i == 1 else i - 1, turn_id=(i + 1) // 2, part=part))
    storage.append_turn(agent_id, records)


def test_goal_registered_in_default_toolset_by_default(storage: Storage) -> None:
    """goal 默认注册且默认解锁；config 关闭 goal_tool 时隐藏。"""
    spec = build_default_toolset_spec(1, storage)
    resolved = spec.resolve({})
    assert [tool.name for tool in resolved] == ["goal"]
    # config 显式关闭 goal_tool：goal 消失（session_history 仍受压缩门控，同样不可见）。
    locked = spec.resolve({}, config={"goal_tool": False})
    assert [tool.name for tool in locked] == []


def test_goal_committed_segments_flow_into_compaction(tmp_path) -> None:
    """压缩衔接（声明优先）：goal/focus 声明经 runner 直落 segments，
    内部会话 prompt 收到已声明段说明且其区间不得重复声明。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        from g2_harness_runtime.agent_loop import Agent, _load_declared_segments

        agent = Agent(1)
        agent.storage = storage
        agent.compaction_session_enabled = True
        agent.context_options = agent.context_options.__class__(window_tokens=1000)
        for turn in (1, 2, 3):
            agent.append(turn, Input("x" * 1000))
            agent.append(turn, Assistant("x" * 1000))
            agent.append(turn, TurnEnd(Completed()))
        storage.append_turn(1, list(agent.records))
        # work 声明主目标 + 焦点（焦点行 until 封到 head）。
        goal_tool = GoalTool(storage, 1)
        env = Env(cwd=".")
        assert goal_tool.invoke(Call(id="w1", name="goal", arguments='{"action": "create", "type": "target", "title": "main goal"}'), env).failed is False
        assert goal_tool.invoke(Call(id="w2", name="goal", arguments='{"action": "create", "type": "focus", "title": "declared early work"}'), env).failed is False
        rows = storage.load_segments(1)
        assert any(row.item_type == "focus" and "declared early work" in row.text for row in rows)
        # runner 的 declared 读取应重建区间（focus 行 until 封到当前 head=9）。
        declared = _load_declared_segments(storage, 1, 1, 9)
        assert declared and any(d.to_seq == 9 for d in declared)
        # 内部会话兜底时 prompt 含已声明说明。
        captured: dict[str, object] = {}

        class _CaptureModel:
            name = "capture"

            def request(self, value):
                """捕获首条 prompt 后失败，触发整体放弃但不影响断言。"""
                from g0_core.harness_types.model_contract import ModelCallError

                if not captured:
                    captured["prompt"] = value.history[0].part.text
                raise ModelCallError("Failed")

        from g2_harness_runtime import compaction_session

        compaction_session.run(_CaptureModel(), list(agent.records), 0, 9, 9, "instr", Control(), declared=declared)
        prompt = captured["prompt"]
        assert "already declared" in prompt and "declared early work" in prompt
        # cancel 后的声明投影：cancelled 行作为封闭段出现在 prompt 的 already-declared 说明里。
        assert goal_tool.invoke(Call(id="w3", name="goal", arguments='{"action": "finish", "type": "focus", "status": "cancelled", "reason": "wrong direction"}'), env).failed is False
        cancelled_declared = _load_declared_segments(storage, 1, 1, 9)
        assert any("[cancelled]" in d.note for d in cancelled_declared)
        # 未压缩时 session_history 不解锁，work 始终可见。
        spec = build_default_toolset_spec(1, storage)
        assert [tool.name for tool in spec.resolve({})] == ["goal"]
        assert last_summary(agent.records) is None
    finally:
        storage.close()


def test_compaction_declared_overlap_rejected() -> None:
    """声明段的 focus id 与 seq 锚点校验：[focus=K] 必须引用声明过的 id。"""
    from g1_harness_tools.context.state import CompactionSessionTools, CompactionState, DeclaredSegment

    history = [Record(id=i, parent_id=None if i == 1 else i - 1, turn_id=1, part=Input(f"in {i}")) for i in range(1, 7)]
    tools = CompactionSessionTools(
        CompactionState(), history, 6,
        declared=(DeclaredSegment(from_seq=1, to_seq=3, note="early goal", focus_id=1),),
        valid_focus_ids=(1,),
    )
    # 未声明的 focus id：拒绝并指出声明范围。
    problem = tools.focus_problem(2)
    assert problem is not None and "focus 2 does not exist" in problem
    # 已声明的 focus id：放行。
    assert tools.focus_problem(1) is None
    # seq 锚点校验仍在：范围内存在的 [seq=N] 通过，范围内不存在的拒绝。
    assert tools.seq_problem(3) is None
    assert tools.seq_problem(0) is not None and "does not exist" in tools.seq_problem(0)


def test_compact_if_needed_sums_work_rows_into_runner(tmp_path) -> None:
    """端到端：compact_if_needed 走 runner 时声明段直落 segments（声明优先、重建兜底）。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        from g2_harness_runtime.agent_loop import Agent

        agent = Agent(1)
        agent.storage = storage
        agent.compaction_session_enabled = True
        agent.context_options = agent.context_options.__class__(window_tokens=1000)
        for turn in (1, 2, 3):
            agent.append(turn, Input("x" * 1000))
            agent.append(turn, Assistant("x" * 1000))
            agent.append(turn, TurnEnd(Completed()))
        storage.append_turn(1, list(agent.records))
        goal_tool = GoalTool(storage, 1)
        env = Env(cwd=".")
        assert goal_tool.invoke(Call(id="w1", name="goal", arguments='{"action": "create", "type": "target", "title": "main"}'), env).failed is False
        assert goal_tool.invoke(Call(id="w2", name="goal", arguments='{"action": "create", "type": "focus", "title": "declared"}'), env).failed is False
        # 压缩用单发路径（session_runner=None）只追加检查点，不重复写声明段。
        compact_if_needed(
            _OneShotSummaryModel("compacted"),
            list(agent.records), 4, 80_000, agent.context_options, Control(), agent.append,
        )
        assert last_summary(agent.records) is not None
        # segments 只含 work 声明的行：声明优先，未被内部会话重复覆盖。
        rows = storage.load_segments(1)
        assert any(row.item_type == "focus" and row.text.endswith("declared") for row in rows)
        assert not any(row.item_type == "segment" for row in rows)
    finally:
        storage.close()
