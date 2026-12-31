"""压缩会话与门控的集成测试：压缩后解锁 session_history，rewind 后重新上锁。"""

import pytest

from g0_core.harness_types.record import Assistant, Completed, Control, Input, Record, Summary, TurnEnd
from g0_core.harness_types.tool_contract import Call
from g1_harness_context import compact_if_needed, last_summary
from g1_harness_storage import Storage
from g1_harness_tools.assembly.gating import FLAG_COMPACTED
from g2_harness_runtime.agent_loop import Agent
from g2_harness_runtime.compaction_session import run as run_compaction_session
from g2_harness_runtime.scheduler import build_default_toolset_spec
from g1_prompt import registry as prompt_registry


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


def _seed(agent: Agent) -> None:
    """3 个满 turn：Input + Assistant + TurnEnd。"""
    for turn in (1, 2, 3):
        agent.append(turn, Input("x" * 1000))
        agent.append(turn, Assistant("x" * 1000))
        agent.append(turn, TurnEnd(Completed()))


def _flags(agent: Agent) -> dict[str, bool]:
    """当前 flags：压缩状态决定 FLAG_COMPACTED。"""
    return {FLAG_COMPACTED: last_summary(agent.records) is not None}


def test_gate_unlocks_after_compaction_and_relocks_after_rewind(tmp_path) -> None:
    """压缩写入 Summary 后解锁；rewind 掉检查点后重新上锁。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        agent = Agent(1)
        agent.storage = storage
        agent.context_options = agent.context_options.__class__(window_tokens=1000)
        _seed(agent)
        spec = build_default_toolset_spec(1, storage)
        assert [tool.name for tool in spec.resolve(_flags(agent))] == ["goal", "done", "help"]
        model = _OneShotSummaryModel("compacted summary")
        compact_if_needed(model, agent.records, 4, 80_000, agent.context_options, Control(), agent.append, prompts=prompt_registry)
        assert last_summary(agent.records) is not None
        assert [tool.name for tool in spec.resolve(_flags(agent))] == ["goal", "done", "session_history", "help"]
        # rewind 掉检查点所在边界，flags 重新为假。
        agent.rollback_to(0)
        assert [tool.name for tool in spec.resolve(_flags(agent))] == ["goal", "done", "help"]
    finally:
        storage.close()


def test_compaction_session_artifacts_persist_and_query_back(tmp_path) -> None:
    """内部会话产物（context_sections + Focus Index）落库后能被 session_history 查回。"""

    from g1_harness_tools.context.state import CompactionSessionTools, CompactionState
    from g1_harness_tools.context.tools import build_inner_tools

    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        agent = Agent(1)
        agent.storage = storage
        _seed(agent)
        history = list(agent.records)[:6]
        storage.append_turn(1, history)  # entry 动作要从 Storage 读回历史
        state = CompactionState()
        session_tools = CompactionSessionTools(state, history, 6)
        (compaction,) = build_inner_tools(session_tools, prompts=prompt_registry)
        assert compaction.invoke(Call(id="w", name="context", arguments='{"action": "write", "section": "objective", "text": "summarize"}'), None).failed is False  # type: ignore[arg-type]
        assert compaction.invoke(Call(id="a", name="context", arguments='{"action": "write", "section": "completed", "text": "- user asked [seq=2]"}'), None).failed is False  # type: ignore[arg-type]
        assert compaction.invoke(Call(id="c", name="context", arguments='{"action": "commit"}'), None).failed is False  # type: ignore[arg-type]
        # 用 runner 的落库语义写 Storage：sections 落 context_sections；定稿文本写成 Summary 记录。
        from g1_harness_tools.context.commit import compile_sections

        sections = [(name, draft.text, draft.refs) for name, draft in state.sections.items()]
        storage.add_context_sections(1, 6, sections)
        summary_text = compile_sections(session_tools)
        storage.append_turn(1, [Record(id=7, parent_id=6, turn_id=3, part=Summary(until=6, text=summary_text))])
        spec = build_default_toolset_spec(1, storage)
        # 压缩状态来自 Summary：这里直接置 flags 模拟压缩后。
        tools = spec.resolve({FLAG_COMPACTED: True})
        assert [tool.name for tool in tools] == ["goal", "done", "session_history", "help"]
        history_tool = next(tool for tool in tools if tool.name == "session_history")
        result = history_tool.invoke(Call(id="q", name="session_history", arguments='{"action": "summary"}'), None)  # type: ignore[arg-type]
        assert result.failed is False
        # overview 是 Summary 原文（定稿）的大纲：段名 + 首行 —— 与模型看到的摘要对得上。
        assert "summary until=6" in result.output
        assert "Objective: summarize" in result.output
        assert "Completed: - user asked" in result.output
        result = history_tool.invoke(Call(id="q2", name="session_history", arguments='{"action": "read", "seq": 2}'), None)  # type: ignore[arg-type]
        assert result.failed is False
        assert result.output.startswith("[seq=2] assistant")
        listed = history_tool.invoke(Call(id="q3", name="session_history", arguments='{"action": "list", "limit": 3}'), None)  # type: ignore[arg-type]
        assert "history: 7 total" in listed.output and "[seq=1]" in listed.output
        queried = history_tool.invoke(Call(id="q4", name="session_history", arguments='{"action": "query", "pattern": "summarize"}'), None)  # type: ignore[arg-type]
        assert "[seq=7] summary:" in queried.output
    finally:
        storage.close()
