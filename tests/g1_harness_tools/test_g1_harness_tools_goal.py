"""goal 工具（target + focus 双层任务状态）与 segments 存储的测试。

一个 type 枚举（target | focus）+ 四个动词：create / update / finish / query。
焦点线性：create → finish，一次一个 active（没有 id）。
"""

import json

import pytest

from g0_core.harness_types.record import Record
from g0_core.harness_types.tool_contract import Call, Env
from g1_harness_storage import Storage
from g1_harness_tools.goal_tool import GoalTool


def _call(action: str, **extra: object) -> Call:
    """构造一次 goal 工具调用：整数按数字写入 JSON，其余按字符串。"""
    parts = [f'"action": "{action}"']
    for key, value in extra.items():
        rendered = str(value) if isinstance(value, int) and not isinstance(value, bool) else json.dumps(value)
        parts.append(f'"{key}": {rendered}')
    return Call(id="c1", name="goal", arguments="{" + ", ".join(parts) + "}")


@pytest.fixture
def storage(tmp_path):
    """临时目录里的独立库：每个测试一个新 sessions.db。"""
    s = Storage.open(str(tmp_path / "sessions.db"))
    yield s
    s.close()


def _seed_history(storage: Storage, agent_id: int, count: int) -> None:
    """写入 count 条 Input/Assistant 交替的记录，产生 seq 1..count。"""
    from g0_core.harness_types.record import Assistant, Input

    records: list[Record] = []
    for i in range(1, count + 1):
        part = Input(f"in {i}") if i % 2 == 1 else Assistant(f"out {i}")
        records.append(Record(id=i, parent_id=None if i == 1 else i - 1, turn_id=(i + 1) // 2, part=part))
    storage.append_turn(agent_id, records)


def test_target_lifecycle(storage: Storage) -> None:
    """create target → finish target 生命周期；已有 active target 时 create 被拒；完成后可再建。"""
    _seed_history(storage, 1, 4)
    tool = GoalTool(storage, 1)
    env = Env(cwd=".")
    result = tool.invoke(_call("create", type="target", title="refactor parser", brief="main line"), env)
    assert not result.failed and "target created" in result.output
    result = tool.invoke(_call("create", type="target", title="another"), env)
    assert result.failed and "already active" in result.output
    rows = storage.load_segments(1)
    assert rows[0].item_type == "goal" and "target[active]" in rows[0].text and "refactor parser" in rows[0].text
    result = tool.invoke(_call("finish", type="target"), env)
    assert not result.failed and "target done" in result.output
    assert tool.invoke(_call("create", type="target", title="second target"), env).failed is False
    rows = storage.load_segments(1)
    assert any(row.item_type == "goal" and "[done]" in row.text for row in rows)


def test_finish_target_without_active_is_allowed(storage: Storage) -> None:
    """没有 active 目标时 finish target 仍然成功（只表示 turn 完成）。"""
    _seed_history(storage, 2, 2)
    tool = GoalTool(storage, 2)
    result = tool.invoke(_call("finish", type="target"), Env(cwd="."))
    assert not result.failed and "no active target" in result.output


def test_update_target_changes_title_or_brief(storage: Storage) -> None:
    """update type=target 改 title/brief，只覆盖给出的字段；没有 target 报错。"""
    _seed_history(storage, 7, 4)
    tool = GoalTool(storage, 7)
    env = Env(cwd=".")
    assert tool.invoke(_call("update", type="target", title="x"), env).failed
    assert tool.invoke(_call("create", type="target", title="main", brief="first brief"), env).failed is False
    result = tool.invoke(_call("update", type="target", title="renamed"), env)
    assert not result.failed and "target updated" in result.output
    listing = tool.invoke(_call("query"), env).output
    assert "target[active] renamed | first brief" in listing
    assert tool.invoke(_call("update", type="target"), env).failed


def test_create_focus_is_linear_one_active_at_a_time(storage: Storage) -> None:
    """create focus 开焦点；active 焦点存在时再 create focus 被拒（先 finish）。"""
    _seed_history(storage, 3, 6)
    tool = GoalTool(storage, 3)
    env = Env(cwd=".")
    result = tool.invoke(_call("create", type="focus", title="alpha", brief="first"), env)
    assert not result.failed and "focus created" in result.output
    again = tool.invoke(_call("create", type="focus", title="beta"), env)
    assert again.failed and "already active" in again.output
    # finish 之后可以开下一个焦点；行 until 记录 head。
    assert tool.invoke(_call("finish", type="focus"), env).failed is False
    beta = tool.invoke(_call("create", type="focus", title="beta"), env)
    assert not beta.failed
    rows = storage.load_segments(3)
    assert any(row.item_type == "focus" and "active" in row.text and "beta" in row.text for row in rows)
    assert any(row.item_type == "focus" and "done" in row.text and "alpha" in row.text for row in rows)


def test_finish_focus_cancelled_requires_reason_and_writes_cancel_note(storage: Storage) -> None:
    """finish type=focus status=cancelled 必填 reason，写 cancelled 行 + cancel 记录；status 非法拒绝。"""
    _seed_history(storage, 4, 6)
    tool = GoalTool(storage, 4)
    env = Env(cwd=".")
    # 没有 active 焦点：finish 拒绝。
    assert tool.invoke(_call("finish", type="focus"), env).failed
    assert tool.invoke(_call("create", type="focus", title="wrong"), env).failed is False
    assert tool.invoke(_call("finish", type="focus", status="weird"), env).failed
    assert tool.invoke(_call("finish", type="focus", status="cancelled"), env).failed  # 缺 reason
    result = tool.invoke(_call("finish", type="focus", status="cancelled", reason="wrong direction"), env)
    assert not result.failed and "focus cancelled" in result.output
    rows = storage.load_segments(4)
    assert any(row.item_type == "focus" and "[cancelled]" in row.text and "wrong" in row.text for row in rows)
    assert any(row.item_type == "switch" and "cancel: wrong because wrong direction" in row.text for row in rows)
    # 取消后没有 active 焦点，可以开下一个。
    assert tool.invoke(_call("create", type="focus", title="next"), env).failed is False


def test_focus_cannot_be_edited_only_extended(storage: Storage) -> None:
    """update type=focus 只接受 count（延长预算一次）；给 title/brief 被拒（focus 不可改）。"""
    _seed_history(storage, 5, 4)
    tool = GoalTool(storage, 5, extend_max=5)
    env = Env(cwd=".")
    # 没有焦点：update 拒绝。
    assert tool.invoke(_call("update", type="focus", count=2), env).failed
    assert tool.invoke(_call("create", type="focus", title="alpha"), env).failed is False
    assert tool.invoke(_call("update", type="focus", title="renamed"), env).failed
    assert tool.invoke(_call("update", type="focus", count=6), env).failed
    assert tool.invoke(_call("update", type="focus", count=-1), env).failed
    result = tool.invoke(_call("update", type="focus", count=3), env)
    assert not result.failed and "extended" in result.output
    rows = storage.load_segments(5)
    assert any(row.item_type == "extend" and "extend: alpha +3" in row.text for row in rows)
    again = tool.invoke(_call("update", type="focus", count=2), env)
    assert again.failed and "already extended once" in again.output
    # finish 后下一个焦点可以重新 extend。
    assert tool.invoke(_call("finish", type="focus"), env).failed is False
    assert tool.invoke(_call("create", type="focus", title="beta"), env).failed is False
    assert tool.invoke(_call("update", type="focus", count=1), env).failed is False


def test_finish_target_closes_target_and_active_focus(storage: Storage) -> None:
    """finish type=target 收尾 active target 与 active focus（各落 done 行）；没有 target 也能调用。"""
    _seed_history(storage, 11, 4)
    tool = GoalTool(storage, 11)
    env = Env(cwd=".")
    assert tool.invoke(_call("finish", type="target"), env).failed is False
    assert tool.invoke(_call("create", type="target", title="main"), env).failed is False
    assert tool.invoke(_call("create", type="focus", title="sub"), env).failed is False
    result = tool.invoke(_call("finish", type="target"), env)
    assert not result.failed and "target done: main" in result.output and "sub" in result.output, result.output
    rows = storage.load_segments(11)
    assert any(row.item_type == "goal" and "[done]" in row.text for row in rows)
    assert any(row.item_type == "focus" and "[done]" in row.text and "sub" in row.text for row in rows)


def test_query_shows_target_and_recent_focuses_with_total(storage: Storage) -> None:
    """query：target 行 + 最近 limit 条 focus（默认 10）；offset 从最新往回跳；带总数；负数拒绝。"""
    _seed_history(storage, 12, 4)
    tool = GoalTool(storage, 12)
    env = Env(cwd=".")
    assert "target: (none)" in tool.invoke(_call("query"), env).output
    assert "focus: (none)" in tool.invoke(_call("query"), env).output
    assert tool.invoke(_call("create", type="target", title="main"), env).failed is False
    for name in ("a", "b", "c"):
        assert tool.invoke(_call("create", type="focus", title=name), env).failed is False
        assert tool.invoke(_call("finish", type="focus"), env).failed is False
    assert tool.invoke(_call("create", type="focus", title="d"), env).failed is False
    full = tool.invoke(_call("query"), env).output
    assert "target: target[active] main" in full
    assert "focus: 4 total (showing 1-4 of 4; limit 10, offset 0)" in full
    assert "focus" in full and "[done] a" in full and "* [active] d" in full
    recent1 = tool.invoke(_call("query", limit=1), env).output
    assert "focus: 4 total (showing 4-4 of 4; limit 1, offset 0)" in recent1
    assert "* [active] d" in recent1 and "[done] a" not in recent1
    older = tool.invoke(_call("query", limit=1, offset=1), env).output
    assert "focus: 4 total (showing 3-3 of 4; limit 1, offset 1)" in older
    assert "[done] c" in older
    empty = tool.invoke(_call("query", limit=5, offset=5), env).output
    assert "focus: 4 total" in empty and "empty" in empty
    assert tool.invoke(_call("query", limit=-1), env).failed
    assert tool.invoke(_call("query", offset=-1), env).failed
    assert tool.recent_focus_lines(2) == ["[done] c", "[active] d"]


def test_cancel_soft_delete_and_declared_projection(storage: Storage) -> None:
    """取消的焦点不进 query 列表，但压缩声明投影带 [cancelled] 标记（压缩模型要看到）。"""
    from g2_harness_runtime.agent_loop import _load_declared_segments

    _seed_history(storage, 8, 6)
    tool = GoalTool(storage, 8)
    env = Env(cwd=".")
    assert tool.invoke(_call("create", type="target", title="main"), env).failed is False
    assert tool.invoke(_call("create", type="focus", title="mistake"), env).failed is False
    result = tool.invoke(_call("finish", type="focus", status="cancelled", reason="wrong direction"), env)
    assert not result.failed
    listing = tool.invoke(_call("query"), env).output
    assert "cancelled" not in listing and "mistake" not in listing
    declared = _load_declared_segments(storage, 8, 1, 6)
    assert any("[cancelled]" in d.note and "mistake" in d.note for d in declared)
