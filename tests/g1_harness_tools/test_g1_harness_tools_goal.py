"""goal 工具（target + focus 双层任务状态）与 segments 存储的测试。

动作命名按层分组：target / target_edit / target_complete / focus_next /
focus_extend / focus_complete / focus_cancel / focus_edit / list。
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
    """target → target_complete 生命周期；已有 active target 时 target 被拒绝；完成后可再设。"""
    _seed_history(storage, 1, 4)
    tool = GoalTool(storage, 1)
    env = Env(cwd=".")
    result = tool.invoke(_call("target", title="refactor parser", brief="main line"), env)
    assert not result.failed, result.output
    result = tool.invoke(_call("target", title="another"), env)
    assert result.failed and "already active" in result.output
    rows = storage.load_segments(1)
    assert rows[0].item_type == "goal" and "target[active]" in rows[0].text and "refactor parser" in rows[0].text
    result = tool.invoke(_call("target_complete"), env)
    assert not result.failed and "target done" in result.output
    assert tool.invoke(_call("target", title="second target"), env).failed is False
    rows = storage.load_segments(1)
    assert any(row.item_type == "goal" and "[done]" in row.text for row in rows)


def test_target_complete_without_active_target_is_allowed(storage: Storage) -> None:
    """没有 active 目标时 target_complete 仍然成功（只表示 turn 完成）。"""
    _seed_history(storage, 2, 2)
    tool = GoalTool(storage, 2)
    result = tool.invoke(_call("target_complete"), Env(cwd="."))
    assert not result.failed and "no active target" in result.output


def test_target_edit_updates_title_or_brief(storage: Storage) -> None:
    """target_edit 改 title/brief，只覆盖给出的字段；没有 target 时报错。"""
    _seed_history(storage, 7, 4)
    tool = GoalTool(storage, 7)
    env = Env(cwd=".")
    assert tool.invoke(_call("target_edit", title="x"), env).failed
    assert tool.invoke(_call("target", title="main", brief="first brief"), env).failed is False
    result = tool.invoke(_call("target_edit", title="renamed"), env)
    assert not result.failed, result.output
    listing = tool.invoke(_call("list"), env).output
    assert "target[active] renamed | first brief" in listing
    assert tool.invoke(_call("target_edit"), env).failed


def test_focus_next_supersedes_and_writes_switch_note(storage: Storage) -> None:
    """focus_next(title)：旧 active 焦点封到 head 并写 switch 记录；返回新焦点 id。"""
    _seed_history(storage, 3, 6)
    tool = GoalTool(storage, 3)
    env = Env(cwd=".")
    first = tool.invoke(_call("focus_next", title="alpha", brief="first"), env)
    assert not first.failed and "focus 1 set" in first.output, first.output
    assert tool.invoke(_call("focus_next", title="beta"), env).failed is False
    rows = storage.load_segments(3)
    texts = [(row.item_type, row.text, row.until_id) for row in rows]
    assert any(item == "focus" and "superseded" in text and "alpha" in text for item, text, _u in texts)
    assert any(item == "focus" and "active" in text and "beta" in text for item, text, _u in texts)
    switch_rows = [(x, u) for t, x, u in texts if t == "switch"]
    assert switch_rows and "switch: alpha -> beta" in switch_rows[0][0]
    assert switch_rows[0][1] == 6  # until = 当前 head


def test_focus_next_resumes_existing_and_focus_complete(storage: Storage) -> None:
    """focus_next(id, reason) 切回未完成焦点并写带原因的切换记录；focus_complete 完成焦点。"""
    _seed_history(storage, 4, 6)
    tool = GoalTool(storage, 4)
    env = Env(cwd=".")
    assert tool.invoke(_call("focus_next", title="alpha"), env).failed is False
    assert tool.invoke(_call("focus_next", title="beta"), env).failed is False
    result = tool.invoke(_call("focus_next", id=1, reason="blocked on beta"), env)
    assert not result.failed, result.output
    rows = storage.load_segments(4)
    switches = [row.text for row in rows if row.item_type == "switch"]
    assert any("switch: beta -> alpha because blocked on beta" in text for text in switches)
    # 不存在的 id 报错；已完成焦点不能再切回 / 再完成。
    assert tool.invoke(_call("focus_next", id=9, reason="x"), env).failed
    result = tool.invoke(_call("focus_complete", id=2), env)
    assert not result.failed
    assert tool.invoke(_call("focus_complete", id=2), env).failed
    assert tool.invoke(_call("focus_next", id=2, reason="again"), env).failed
    rows = storage.load_segments(4)
    assert any(row.item_type == "focus" and "done" in row.text and "beta" in row.text for row in rows)


def test_focus_complete_edit_cancel_default_to_active_focus(storage: Storage) -> None:
    """focus_complete / focus_edit / focus_cancel 省略 id 时作用于当前 active 焦点。"""
    _seed_history(storage, 15, 4)
    tool = GoalTool(storage, 15)
    env = Env(cwd=".")
    assert tool.invoke(_call("focus_complete"), env).failed  # 没有 active focus
    assert tool.invoke(_call("focus_next", title="alpha"), env).failed is False
    edited = tool.invoke(_call("focus_edit", brief="more detail"), env)
    assert not edited.failed and "focus 1 edited" in edited.output
    completed = tool.invoke(_call("focus_complete"), env)
    assert not completed.failed and "focus 1 done" in completed.output
    # 再开一个焦点并取消（省略 id = active）。
    assert tool.invoke(_call("focus_next", title="beta"), env).failed is False
    cancelled = tool.invoke(_call("focus_cancel", reason="wrong path"), env)
    assert not cancelled.failed and "focus 2 cancelled" in cancelled.output
    assert any(row.item_type == "switch" and "cancel: beta because wrong path" in row.text for row in storage.load_segments(15))


def test_goal_list_shows_target_and_focus_stack(storage: Storage) -> None:
    """list 列 target 与最近焦点（active 标 *，id 是 1 起序号）。"""
    _seed_history(storage, 5, 4)
    tool = GoalTool(storage, 5)
    env = Env(cwd=".")
    result = tool.invoke(_call("list"), env)
    assert "target: (none)" in result.output and "focus: (none)" in result.output
    assert tool.invoke(_call("target", title="main"), env).failed is False
    assert tool.invoke(_call("focus_next", title="one"), env).failed is False
    assert tool.invoke(_call("focus_next", title="two"), env).failed is False
    result = tool.invoke(_call("list"), env)
    assert "target: target[active] main" in result.output
    assert "* focus 2: [active] two" in result.output
    assert "focus 1: [superseded] one" in result.output


def test_focus_next_requires_title_or_id_and_reason_for_resume(storage: Storage) -> None:
    """focus_next 既没有 title 也没有 id 失败；用 id 切回时必须带 reason。"""
    _seed_history(storage, 6, 2)
    tool = GoalTool(storage, 6)
    env = Env(cwd=".")
    assert tool.invoke(_call("focus_next"), env).failed
    assert tool.invoke(_call("focus_next", id=1), env).failed
    assert "reason" in tool.invoke(_call("focus_next", id=1), env).output


def test_focus_edit_updates_title_or_brief(storage: Storage) -> None:
    """focus_edit(id, ...) 改焦点标题/简介；未给出的字段保留。"""
    _seed_history(storage, 7, 4)
    tool = GoalTool(storage, 7)
    env = Env(cwd=".")
    assert tool.invoke(_call("focus_next", title="alpha", brief="keep me"), env).failed is False
    result = tool.invoke(_call("focus_edit", id=1, brief="updated brief"), env)
    assert not result.failed, result.output
    listing = tool.invoke(_call("list"), env).output
    assert "focus 1: [active] alpha" in listing
    rows = storage.load_segments(7)
    assert any(row.text == "focus[active] alpha | updated brief" for row in rows)
    assert tool.invoke(_call("focus_edit"), env).failed
    assert tool.invoke(_call("focus_edit", id=9, title="x"), env).failed


def test_goal_cancel_soft_delete_and_projection(storage: Storage) -> None:
    """cancel 是软删：cancelled 行落库、list 不展示、声明投影带 [cancelled] 标记。"""
    from g2_harness_runtime.agent_loop import _load_declared_segments

    _seed_history(storage, 8, 6)
    tool = GoalTool(storage, 8)
    env = Env(cwd=".")
    assert tool.invoke(_call("target", title="main"), env).failed is False
    assert tool.invoke(_call("focus_next", title="mistake"), env).failed is False
    assert tool.invoke(_call("focus_next", title="good"), env).failed is False
    # 主线（id=0）不是焦点，不能取消。
    assert "does not exist" in tool.invoke(_call("focus_cancel", id=0, reason="nope"), env).output
    # cancel 必填 reason。
    assert tool.invoke(_call("focus_cancel", id=1), env).failed and "requires reason" in tool.invoke(_call("focus_cancel", id=1), env).output
    # 声明 focus third 再把 active 切回 good，然后取消开错的 mistake。
    assert tool.invoke(_call("focus_next", title="third"), env).failed is False
    assert tool.invoke(_call("focus_next", id=1, reason="back to good"), env).failed is False
    rows = tool._focus_rows()
    mistake_id = next(fid for fid, status, title, _u in rows if title == "mistake")
    third_id = next(fid for fid, status, title, _u in rows if title == "third")
    # 已 superseded 的 third 不许取消（保留切换痕迹）。
    assert tool.invoke(_call("focus_cancel", id=third_id, reason="x"), env).failed
    # active 的 mistake 可取消；落库是 cancelled 行 + switch 形式的取消记录。
    result = tool.invoke(_call("focus_cancel", id=mistake_id, reason="wrong direction"), env)
    assert not result.failed, result.output
    stored = storage.load_segments(8)
    cancelled_rows = [row for row in stored if row.item_type == "focus" and "[cancelled]" in row.text and "mistake" in row.text]
    assert cancelled_rows and cancelled_rows[-1].until_id is not None
    assert any(row.item_type == "switch" and "cancel: mistake because wrong direction" in row.text for row in stored)
    # list 不再展示 cancelled 行。
    listing = tool.invoke(_call("list"), env).output
    assert "cancelled" not in listing and "mistake" not in listing
    # 声明投影必须带上 cancelled 段（压缩模型要看到这段工作被取消过）：
    # 取消把 mistake 封到当前 head（seq 6），区间 [1, 6] 落在压缩范围内。
    declared = _load_declared_segments(storage, 8, 1, 6)
    assert any("[cancelled]" in d.note and "mistake" in d.note for d in declared)
    # done 保留：focus_complete good 后不许取消。
    rows = tool._focus_rows()
    good_id = next(fid for fid, status, title, _u in rows if title == "good")
    assert tool.invoke(_call("focus_complete", id=good_id), env).failed is False
    assert tool.invoke(_call("focus_cancel", id=good_id, reason="x"), env).failed
    # 重复取消拒绝。
    assert tool.invoke(_call("focus_cancel", id=mistake_id, reason="again"), env).failed
    # 不存在的 id 报错。
    assert tool.invoke(_call("focus_cancel", id=99, reason="x"), env).failed


def test_focus_extend_once_and_bounds(storage: Storage) -> None:
    """focus_extend：active focus 可一次性延长（count 0..extend_max）；第二次拒绝；无 active focus 拒绝。"""
    _seed_history(storage, 10, 4)
    tool = GoalTool(storage, 10, extend_max=5)
    env = Env(cwd=".")
    assert tool.invoke(_call("focus_extend", count=2), env).failed
    assert tool.invoke(_call("focus_next", title="alpha"), env).failed is False
    assert tool.invoke(_call("focus_extend", count=6), env).failed
    assert tool.invoke(_call("focus_extend", count=-1), env).failed
    result = tool.invoke(_call("focus_extend", count=3), env)
    assert not result.failed and "extended by 3" in result.output, result.output
    rows = storage.load_segments(10)
    assert any(row.item_type == "extend" and "extend: alpha +3" in row.text for row in rows)
    again = tool.invoke(_call("focus_extend", count=2), env)
    assert again.failed and "already extended once" in again.output
    assert tool.invoke(_call("focus_next", title="beta"), env).failed is False
    assert tool.invoke(_call("focus_extend", count=1), env).failed is False


def test_target_complete_closes_target_and_active_focus(storage: Storage) -> None:
    """target_complete：收尾 active target 与 active focus（各落 done 行）；没有 target 也能调用。"""
    _seed_history(storage, 11, 4)
    tool = GoalTool(storage, 11)
    env = Env(cwd=".")
    assert tool.invoke(_call("target_complete"), env).failed is False
    assert tool.invoke(_call("target", title="main"), env).failed is False
    assert tool.invoke(_call("focus_next", title="sub"), env).failed is False
    result = tool.invoke(_call("target_complete"), env)
    assert not result.failed and "target done: main" in result.output and "sub" in result.output, result.output
    rows = storage.load_segments(11)
    assert any(row.item_type == "goal" and "[done]" in row.text for row in rows)
    assert any(row.item_type == "focus" and "[done]" in row.text and "sub" in row.text for row in rows)


def test_list_shows_recent_focuses_with_total_count(storage: Storage) -> None:
    """list(limit, offset)：默认最近 10 条；offset 从最新往回跳；表头带总数；负数拒绝。"""
    _seed_history(storage, 12, 4)
    tool = GoalTool(storage, 12)
    env = Env(cwd=".")
    for name in ("a", "b", "c"):
        assert tool.invoke(_call("focus_next", title=name), env).failed is False
    full = tool.invoke(_call("list"), env).output
    assert "focus: 3 total (showing 1-3 of 3; limit 10, offset 0)" in full
    assert "focus 1: [superseded] a" in full and "focus 3: [active] c" in full
    recent1 = tool.invoke(_call("list", limit=1), env).output
    assert "focus: 3 total (showing 3-3 of 3; limit 1, offset 0)" in recent1
    assert "focus 3: [active] c" in recent1 and "focus 1:" not in recent1
    older = tool.invoke(_call("list", limit=1, offset=1), env).output
    assert "focus: 3 total (showing 2-2 of 3; limit 1, offset 1)" in older
    assert "focus 2: [superseded] b" in older
    empty = tool.invoke(_call("list", limit=5, offset=5), env).output
    assert "focus: 3 total" in empty and "empty" in empty
    assert tool.invoke(_call("list", limit=-1), env).failed
    assert tool.invoke(_call("list", offset=-1), env).failed
    # recent_focus_lines：最近 2 个（id 升序尾部），不含 cancelled。
    recent = tool.recent_focus_lines(2)
    assert recent == ["focus 2: [superseded] b", "focus 3: [active] c"]
