"""g2_harness_runtime.checkpointing：会话状态投影到 checkpoint 帧（view / prompt 通道）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from g0_core.harness_types.record import Assistant, Completed, Input, Record, SessionMeta, Summary, TurnEnd
from g1_harness_storage import Storage
from g1_harness_storage.checkpoint.store import Store
from g1_harness_storage.checkpoint.types import (
    ChannelValue,
    Checkpoint,
    Config,
    EncodedValue,
    Metadata,
)
from g2_harness_runtime import checkpointing
from g2_harness_runtime.agent_loop import Agent


@pytest.fixture
def storage(tmp_path: Path) -> Storage:
    s = Storage.open(str(tmp_path / "sessions.db"))
    try:
        yield s
    finally:
        s.close()


def _record(seq: int, part) -> Record:
    return Record(seq, None if seq == 1 else seq - 1, 1, part)


def test_thread_id_step_and_timestamp() -> None:
    """线程 id 为 session/<id>；step 饱和到 i32；timestamp 是 RFC3339 UTC，负值为空串。"""
    assert checkpointing.thread_id(42) == "session/42"
    assert checkpointing.step_of(3) == 3
    assert checkpointing.step_of(2**40) == 2**31 - 1
    assert checkpointing.timestamp(0) == "1970-01-01T00:00:00Z"
    assert checkpointing.timestamp(1_704_067_200_000) == "2024-01-01T00:00:00Z"
    assert checkpointing.timestamp(-1) == ""


def test_save_latest_view_and_parent_chain(storage: Storage) -> None:
    """save 自动衔接父帧；latest/view_of/prompt_of 解码 view 与 prompt 通道。"""
    store = Store(storage)
    first = checkpointing.save(
        store,
        7,
        checkpointing.View(record_id=10, record_count=2, turn_id=2),
        "system prompt",
        checkpointing.Origin.STEP,
        2,
    )
    second = checkpointing.save(
        store,
        7,
        checkpointing.View(record_id=20, record_count=3, turn_id=3, compacted=True, summary_until=5),
        None,
        checkpointing.Origin.UPDATE,
        3,
    )
    assert first.checkpoint_id != second.checkpoint_id
    entry = checkpointing.latest(store, 7)
    assert entry is not None
    assert entry.config.checkpoint_id == second.checkpoint_id
    assert entry.parent_config is not None and entry.parent_config.checkpoint_id == first.checkpoint_id
    view = checkpointing.view_of(entry)
    assert view is not None
    assert view.record_id == 20 and view.record_count == 3 and view.turn_id == 3
    assert view.compacted and view.summary_until == 5
    assert checkpointing.prompt_of(entry) is None
    first_entry = store.get_tuple(Config(thread_id="session/7", checkpoint_id=first.checkpoint_id))
    assert first_entry is not None and checkpointing.prompt_of(first_entry) == "system prompt"
    assert checkpointing.latest(store, 99) is None


def test_save_agent_honours_boundary_summary_and_archived(storage: Storage) -> None:
    """save_agent 按 record_id 截断视图、投影最后摘要 until，archived 可覆盖。"""
    store = Store(storage)
    agent = Agent(1)
    agent.cwd = "/tmp/work"
    agent.meta = SessionMeta(title="t", archived=False)
    agent.records = [
        _record(1, Input("a")),
        _record(2, Summary(1, "s")),
        _record(3, Assistant("b")),
    ]
    agent.next_id = 4
    agent.next_turn_id = 2
    frame = checkpointing.Frame(
        origin=checkpointing.Origin.UPDATE,
        turn_id=1,
        record_id=2,
        compacted=True,
        archived=True,
    )
    config = checkpointing.save_agent(store, agent, frame)
    entry = store.get_tuple(Config(thread_id="session/1", checkpoint_id=config.checkpoint_id))
    assert entry is not None
    view = checkpointing.view_of(entry)
    assert view is not None
    assert view.record_id == 2 and view.record_count == 2
    assert view.summary_until == 1 and view.compacted and view.archived
    assert view.cwd == "/tmp/work" and view.title == "t"
    assert view.next_id == 4 and view.next_turn_id == 2


def test_save_cold_reads_storage(storage: Storage) -> None:
    """save_cold 从 Storage 历史落一帧（无内存 Agent 时）。"""
    store = Store(storage)
    storage.save_cwd(3, "/tmp/cold")
    storage.append_turn(
        3,
        [
            Record(1, None, 1, Input("hi")),
            Record(2, 1, 1, Assistant("hello")),
            Record(3, 2, 1, TurnEnd(Completed())),
        ],
    )
    config = checkpointing.save_cold(store, storage, 3, True)
    entry = store.get_tuple(Config(thread_id="session/3", checkpoint_id=config.checkpoint_id))
    assert entry is not None
    view = checkpointing.view_of(entry)
    assert view is not None
    assert view.record_id == 3 and view.record_count == 3 and view.turn_id == 1
    assert view.archived and view.next_id == 4


def test_view_of_rejects_unknown_tag_and_invalid_json(storage: Storage) -> None:
    """view 通道 tag 不对抛 UnsupportedEncoding；非法 JSON 抛 InvalidView。"""
    store = Store(storage)
    store.put(
        Config(thread_id="t"),
        Checkpoint(id="x", channel_values=(ChannelValue("view", EncodedValue("utf8", b"{}")),)),
        Metadata(),
    )
    entry = store.get_tuple(Config(thread_id="t"))
    assert entry is not None
    with pytest.raises(checkpointing.UnsupportedEncoding):
        checkpointing.view_of(entry)

    store.put(
        Config(thread_id="t2"),
        Checkpoint(id="x", channel_values=(ChannelValue("view", EncodedValue("json", b"{")),)),
        Metadata(),
    )
    bad = store.get_tuple(Config(thread_id="t2"))
    assert bad is not None
    with pytest.raises(checkpointing.InvalidView):
        checkpointing.view_of(bad)
