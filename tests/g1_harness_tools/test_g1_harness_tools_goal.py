"""goal 工具（target + focus 任务状态）与 done 工具（结束会话）的测试。

target 的 4 个命令：set / update / cancel / show；
focus 只有 1 个命令：focus_next（切到下一个焦点；extend 一次性延长预算）。
done 是独立工具（无参数）：收尾 active goal/focus，没有也成功。
"""

import json

import pytest

from g0_core.harness_types.record import Record
from g0_core.harness_types.tool_contract import Call, Env
from g1_harness_storage import Storage
from g1_harness_tools.done import DoneTool
from g1_harness_tools.goal import GoalTool
from g1_prompt import registry as prompt_registry


def _call(action: str, **extra: object) -> Call:
    """构造一次 goal 工具调用：整数按数字写入 JSON，其余按字符串。"""
    parts = [f'"action": "{action}"']
    for key, value in extra.items():
        rendered = str(value) if isinstance(value, int) and not isinstance(value, bool) else json.dumps(value)
        parts.append(f'"{key}": {rendered}')
    return Call(id="c1", name="goal", arguments="{" + ", ".join(parts) + "}")


def _done(storage: Storage, agent_id: int) -> Call:
    """构造一次 done 工具调用（无参数）。"""
    return Call(id="d1", name="done", arguments="{}")


def _done_tool(storage: Storage, agent_id: int) -> DoneTool:
    """done 工具（收尾 active goal/focus；无参数）。"""
    return DoneTool(storage, agent_id, prompts=prompt_registry)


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


def test_target_set_done_lifecycle(storage: Storage) -> None:
    """set → done 生命周期；已有 active target 时 set 被拒；done 后可再 set。"""
    _seed_history(storage, 1, 4)
    tool = GoalTool(storage, 1, prompts=prompt_registry)
    env = Env(cwd=".")
    result = tool.invoke(_call("set", title="refactor parser", brief="main line"), env)
    assert not result.failed and "target set" in result.output
    result = tool.invoke(_call("set", title="another"), env)
    assert result.failed and "already active" in result.output
    rows = storage.load_segments(1)
    assert rows[0].item_type == "goal" and "target[active]" in rows[0].text and "refactor parser" in rows[0].text
    result = _done_tool(storage, 1).invoke(_done(storage, 1), env)
    assert not result.failed and "target done" in result.output
    assert tool.invoke(_call("set", title="second target"), env).failed is False
    rows = storage.load_segments(1)
    assert any(row.item_type == "goal" and "[done]" in row.text for row in rows)


def test_done_without_active_is_allowed(storage: Storage) -> None:
    """没有 active 目标时 done 仍然成功（只表示 turn 完成）。"""
    _seed_history(storage, 2, 2)
    tool = _done_tool(storage, 2)
    result = tool.invoke(_done(storage, 2), Env(cwd="."))
    assert not result.failed and "no active target" in result.output


def test_update_target_changes_title_or_brief(storage: Storage) -> None:
    """update 改 target 的 title/brief，只覆盖给出的字段；没有 target 报错。"""
    _seed_history(storage, 7, 4)
    tool = GoalTool(storage, 7, prompts=prompt_registry)
    env = Env(cwd=".")
    assert tool.invoke(_call("update", title="x"), env).failed
    assert tool.invoke(_call("set", title="main", brief="first brief"), env).failed is False
    result = tool.invoke(_call("update", title="renamed"), env)
    assert not result.failed and "target updated" in result.output
    listing = tool.invoke(_call("show"), env).output
    assert "target: active, renamed | first brief" in listing
    assert tool.invoke(_call("update"), env).failed


def test_cancel_target_soft_and_can_set_again(storage: Storage) -> None:
    """cancel：放弃 active target（写 target[cancelled]）；之后可以 set 新目标；没有 target 时失败。"""
    _seed_history(storage, 3, 4)
    tool = GoalTool(storage, 3, prompts=prompt_registry)
    env = Env(cwd=".")
    assert tool.invoke(_call("cancel"), env).failed
    assert tool.invoke(_call("set", title="main", brief="b"), env).failed is False
    result = tool.invoke(_call("cancel"), env)
    assert not result.failed and "target cancelled: main" in result.output
    rows = storage.load_segments(3)
    assert any(row.item_type == "goal" and "[cancelled]" in row.text and "main" in row.text for row in rows)
    assert tool.invoke(_call("set", title="next target"), env).failed is False


def test_focus_next_switches_and_writes_switch_note(storage: Storage) -> None:
    """focus_next(title)：切到下一个焦点；旧 active 封为 superseded 并写 switch 记录。"""
    _seed_history(storage, 4, 6)
    tool = GoalTool(storage, 4, prompts=prompt_registry)
    env = Env(cwd=".")
    first = tool.invoke(_call("focus_next", title="alpha", brief="first"), env)
    assert not first.failed and "focus set: alpha" in first.output
    second = tool.invoke(_call("focus_next", title="beta"), env)
    assert not second.failed and "previous focus alpha superseded" in second.output
    rows = storage.load_segments(4)
    assert any(row.item_type == "focus" and "superseded" in row.text and "alpha" in row.text for row in rows)
    assert any(row.item_type == "focus" and "active" in row.text and "beta" in row.text for row in rows)
    switch_rows = [row for row in rows if row.item_type == "switch"]
    assert any("switch: alpha -> beta because focus next" in row.text for row in switch_rows)
    assert switch_rows[0].until_id == 6  # until = 当前 head


def test_focus_next_requires_title(storage: Storage) -> None:
    """focus_next 没有 title：失败（extend 是单独的 focus_extend 命令）。"""
    _seed_history(storage, 5, 2)
    tool = GoalTool(storage, 5, prompts=prompt_registry)
    assert tool.invoke(_call("focus_next"), Env(cwd=".")).failed


def test_focus_extend_once_and_bounds(storage: Storage) -> None:
    """focus_extend(count=…)：一次性延长当前焦点预算（0..extend_max）；第二次拒；新焦点重置。"""
    _seed_history(storage, 6, 4)
    tool = GoalTool(storage, 6, extend_max=5, prompts=prompt_registry)
    env = Env(cwd=".")
    assert tool.invoke(_call("focus_extend", count=2), env).failed  # 没有 active focus
    assert tool.invoke(_call("focus_next", title="alpha"), env).failed is False
    assert tool.invoke(_call("focus_extend", count=6), env).failed
    assert tool.invoke(_call("focus_extend", count=-1), env).failed
    result = tool.invoke(_call("focus_extend", count=3), env)
    assert not result.failed and "alpha +3" in result.output
    rows = storage.load_segments(6)
    assert any(row.item_type == "extend" and "extend: alpha +3" in row.text for row in rows)
    again = tool.invoke(_call("focus_extend", count=2), env)
    assert again.failed and "already extended once" in again.output
    # 下一个焦点可以重新 extend。
    assert tool.invoke(_call("focus_next", title="beta"), env).failed is False
    assert tool.invoke(_call("focus_extend", count=1), env).failed is False


def test_done_closes_target_and_active_focus(storage: Storage) -> None:
    """done：收尾 active target 与 active focus（各落 done 行）；没有 target 也能调用。"""
    _seed_history(storage, 11, 4)
    tool = GoalTool(storage, 11, prompts=prompt_registry)
    env = Env(cwd=".")
    assert _done_tool(storage, 11).invoke(_done(storage, 11), env).failed is False
    assert tool.invoke(_call("set", title="main"), env).failed is False
    assert tool.invoke(_call("focus_next", title="sub"), env).failed is False
    result = _done_tool(storage, 11).invoke(_done(storage, 11), env)
    assert not result.failed and "target done: main" in result.output and "sub" in result.output, result.output
    rows = storage.load_segments(11)
    assert any(row.item_type == "goal" and "[done]" in row.text for row in rows)
    assert any(row.item_type == "focus" and "[done]" in row.text and "sub" in row.text for row in rows)


def test_show_lists_target_and_recent_focuses_with_total(storage: Storage) -> None:
    """show：target 行 + 最近 limit 条 focus（默认 20）；offset 从最新往回跳；带总数；负数拒绝。"""
    _seed_history(storage, 12, 4)
    tool = GoalTool(storage, 12, prompts=prompt_registry)
    env = Env(cwd=".")
    assert "target: none" in tool.invoke(_call("show"), env).output
    assert "focus: none" in tool.invoke(_call("show"), env).output
    assert tool.invoke(_call("set", title="main"), env).failed is False
    for name in ("a", "b", "c", "d"):
        assert tool.invoke(_call("focus_next", title=name), env).failed is False
    full = tool.invoke(_call("show"), env).output
    assert "target: active, main" in full
    assert "focus: 4 total, showing 1-4 of 4, limit 20, offset 0" in full
    assert "focus#1 superseded: a" in full and "* focus#4 active: d" in full
    recent1 = tool.invoke(_call("show", limit=1), env).output
    assert "focus: 4 total, showing 4-4 of 4, limit 1, offset 0" in recent1
    assert "* focus#4 active: d" in recent1 and "focus#1" not in recent1
    older = tool.invoke(_call("show", limit=1, offset=1), env).output
    assert "focus: 4 total, showing 3-3 of 4, limit 1, offset 1" in older
    assert "focus#3 superseded: c" in older
    empty = tool.invoke(_call("show", limit=5, offset=5), env).output
    assert "focus: 4 total" in empty and "empty" in empty
    assert tool.invoke(_call("show", limit=-1), env).failed
    assert tool.invoke(_call("show", offset=-1), env).failed
    assert tool.recent_focus_lines(2) == ["focus#3 superseded: c", "focus#4 active: d"]


def test_declared_projection_covers_focus_segments(storage: Storage) -> None:
    """声明的 focus 段进入压缩投影（_load_declared_segments）：上一段到切换点，active 焦点延伸到范围末尾。"""
    from g0_core.harness_types.record import Assistant as _A
    from g0_core.harness_types.record import Input as _I
    from g2_harness_runtime.agent_loop import _load_declared_segments

    _seed_history(storage, 8, 6)
    tool = GoalTool(storage, 8, prompts=prompt_registry)
    env = Env(cwd=".")
    assert tool.invoke(_call("set", title="main"), env).failed is False
    assert tool.invoke(_call("focus_next", title="alpha"), env).failed is False
    # 推进 head，再切到下一个焦点。
    storage.append_turn(8, [Record(id=7, parent_id=6, turn_id=4, part=_I("more")), Record(id=8, parent_id=7, turn_id=4, part=_A("out"))])
    assert tool.invoke(_call("focus_next", title="beta"), env).failed is False
    declared = _load_declared_segments(storage, 8, 1, 10)
    by_note = {d.note: d for d in declared}
    assert any("alpha" in note for note in by_note) and any("beta" in note for note in by_note)
    beta = next(d for d in declared if "beta" in d.note)
    alpha = next(d for d in declared if "alpha" in d.note)
    assert alpha.to_seq == 8 and beta.from_seq == 9 and beta.to_seq == 10


def test_focus_ids_are_persistent_and_never_reused(storage: Storage) -> None:
    """focus id 写进行文本、终生不变：superseded/done 行沿用同一 id；不同焦点递增不重用。"""
    from g0_core.harness_types.record import Assistant as _A
    from g0_core.harness_types.record import Input as _I

    _seed_history(storage, 16, 4)
    tool = GoalTool(storage, 16, prompts=prompt_registry)
    env = Env(cwd=".")
    assert tool.invoke(_call("focus_next", title="alpha"), env).failed is False
    # 推进 head，让每个焦点拿到不同区间（否则同一 head 上的切换会塌成一段）。
    storage.append_turn(16, [Record(id=5, parent_id=4, turn_id=3, part=_I("more")), Record(id=6, parent_id=5, turn_id=3, part=_A("out"))])
    assert tool.invoke(_call("focus_next", title="beta"), env).failed is False
    storage.append_turn(16, [Record(id=7, parent_id=6, turn_id=4, part=_I("more")), Record(id=8, parent_id=7, turn_id=4, part=_A("out"))])
    rows = storage.load_segments(16)
    texts = [row.text for row in rows if row.item_type == "focus"]
    # alpha: active#1 → superseded#1；beta: active#2。
    assert "focus#1[active] alpha" in texts
    assert "focus#1[superseded] alpha" in texts
    assert "focus#2[active] beta" in texts
    assert _done_tool(storage, 16).invoke(_done(storage, 16), env).failed is False
    texts = [row.text for row in storage.load_segments(16) if row.item_type == "focus"]
    assert "focus#2[done] beta" in texts
    # 新焦点拿 #3，不重用 #1/#2。
    assert tool.invoke(_call("focus_next", title="gamma"), env).failed is False
    texts = [row.text for row in storage.load_segments(16) if row.item_type == "focus"]
    assert "focus#3[active] gamma" in texts
    # 声明投影带持久 id。
    from g2_harness_runtime.agent_loop import _load_declared_segments

    # 声明投影里的 id 就是行文本里的持久 id（focus#1 / focus#2 在旧区间里）。
    declared = _load_declared_segments(storage, 16, 1, 8)
    ids = {d.focus_id for d in declared if d.focus_id is not None}
    assert ids == {1, 2}
    notes = " ".join(d.note for d in declared)
    assert "focus#1[superseded] alpha" in notes and "focus#2[done] beta" in notes


def test_cancel_target_also_closes_active_focus(storage: Storage) -> None:
    """cancel 放弃 target 时一并取消 active 焦点：focus 不能挂在已取消的目标下。"""
    _seed_history(storage, 17, 4)
    tool = GoalTool(storage, 17, prompts=prompt_registry)
    env = Env(cwd=".")
    assert tool.invoke(_call("set", title="main"), env).failed is False
    assert tool.invoke(_call("focus_next", title="f1"), env).failed is False
    result = tool.invoke(_call("cancel"), env)
    assert not result.failed
    assert "target cancelled" in result.output and "focus cancelled" in result.output
    stored = storage.load_segments(17)
    assert any(row.item_type == "goal" and "[cancelled]" in row.text for row in stored)
    assert any(row.item_type == "focus" and "[cancelled]" in row.text and "f1" in row.text for row in stored)
    assert any(row.item_type == "switch" and "cancel: f1 because target cancelled" in row.text for row in stored)
    # 取消后没有 active 焦点，可直接开新的。
    assert tool.invoke(_call("focus_next", title="f2"), env).failed is False


def test_same_head_focus_switches_keep_all_notes_in_projection(storage: Storage) -> None:
    """同一 head 上连续切多个 focus（没有 record 区间）：声明投影里 note 合并，不丢前面的焦点。"""
    from g2_harness_runtime.agent_loop import _load_declared_segments

    _seed_history(storage, 18, 4)
    tool = GoalTool(storage, 18, prompts=prompt_registry)
    env = Env(cwd=".")
    for title in ("A", "B", "C"):
        assert tool.invoke(_call("focus_next", title=title), env).failed is False
    declared = _load_declared_segments(storage, 18, 1, 10)
    notes = " ".join(d.note for d in declared)
    assert "focus#1" in notes and "focus#2" in notes and "focus#3" in notes


def test_focus_budget_counts_from_focus_switch_call(storage: Storage) -> None:
    """预算从「最近一次换焦点的 goal 调用」算起：同一 turn 内切焦点后计数重置，新焦点不立刻超预算。"""
    from g0_core.harness_types.record import Input as _I
    from g0_core.harness_types.record import ToolCallPart as _C
    from g0_core.harness_types.tool_contract import Call as _Call
    from g1_harness_tools.goal import focus_budget_reason, focus_progress

    _seed_history(storage, 19, 2)
    tool = GoalTool(storage, 19, extend_max=5, prompts=prompt_registry)
    env = Env(cwd=".")
    records: list[Record] = [Record(id=1, parent_id=None, turn_id=1, part=_I("task"))]
    seq = 2

    def add(part: object) -> None:
        nonlocal seq
        records.append(Record(id=seq, parent_id=seq - 1, turn_id=1, part=part))  # type: ignore[arg-type]
        seq += 1

    def goal_call(call_id: str, action: str, **extra: object) -> None:
        add(_C(_Call(call_id, "goal", json.dumps({"action": action, **extra}))))
        tool.invoke(_Call(call_id, "goal", json.dumps({"action": action, **extra})), env)

    goal_call("g1", "set", title="T")
    goal_call("g2", "focus_next", title="A")
    # 焦点 A 用掉 2 次工具调用。
    add(_C(_Call("c1", "bash", "{}")))
    add(_C(_Call("c2", "bash", "{}")))
    assert focus_progress(records, 5)[0] == 2
    assert focus_budget_reason(storage, 19, records, 2, 5, prompts=prompt_registry) is None  # 2 <= 2
    # 切到焦点 B（新一轮 reset）：计数清零，budget=2 不超。
    goal_call("g3", "focus_next", title="B")
    assert focus_progress(records, 5)[0] == 0
    assert focus_budget_reason(storage, 19, records, 2, 5, prompts=prompt_registry) is None
    # B 用掉 3 次 → 超 2。
    for i in range(3):
        add(_C(_Call(f"b{i}", "bash", "{}")))
    assert focus_progress(records, 5)[0] == 3
    reason = focus_budget_reason(storage, 19, records, 2, 5, prompts=prompt_registry)
    assert reason is not None and "focus budget exhausted" in reason
