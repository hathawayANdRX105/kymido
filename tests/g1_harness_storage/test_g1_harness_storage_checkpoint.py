"""g1_harness_storage.checkpoint 与 storage 分支能力：uuid、序列化、Store、分支/分叉。"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from g0_core.harness_types.record import Assistant, Completed, Input, Record, TurnEnd
from g1_harness_storage import Storage, migrations
from g1_harness_storage.checkpoint.helpers import create_checkpoint, empty_checkpoint, empty_metadata, value_of, version_of
from g1_harness_storage.checkpoint.id import (
    next_after,
    normalize_uuid,
    uuid6_at,
    uuid7_at,
    uuid_less,
)
from g1_harness_storage.checkpoint.serde import (
    InvalidEncoding,
    decode_blob,
    decode_checkpoint,
    decode_metadata,
    encode_blob,
    encode_checkpoint,
    encode_metadata,
)
from g1_harness_storage.checkpoint.store import (
    Filter,
    InvalidArgument,
    PruneStrategy,
    Query,
    Store,
)
from g1_harness_storage.checkpoint.types import (
    ChannelValue,
    ChannelVersion,
    Checkpoint,
    Config,
    EncodedValue,
    Metadata,
    Origin,
    WriteInput,
    writes_sort_key,
    write_sort_less_than,
)
from g1_harness_storage.errors import InvalidHistory

FIRST_ID = "00000000-0000-6000-8000-000000000001"
SECOND_ID = "00000000-0000-6000-8000-000000000002"
THIRD_ID = "00000000-0000-6000-8000-000000000003"


@pytest.fixture
def storage(tmp_path: Path) -> Storage:
    s = Storage.open(str(tmp_path / "sessions.db"))
    try:
        yield s
    finally:
        s.close()


def _record(seq: int, text: str) -> Record:
    part = Input(text) if seq % 2 == 1 else Assistant(text)
    return Record(seq, None if seq == 1 else seq - 1, (seq + 1) // 2, part)


# ---- id ----


def test_uuid_generation_format_and_order() -> None:
    """uuid6/uuid7 是 36 字符带版本位，且字典序等于时间序；normalize_uuid 接受紧凑形式。"""
    assert migrations.SCHEMA_VERSION == 12
    u7 = uuid7_at(1_700_000_000_000)
    u6 = uuid6_at(1_700_000_000_000)
    assert len(u7) == 36 and u7[14] == "7" and u6[14] == "6"
    parsed7 = uuid.UUID(u7)
    assert parsed7.version == 7 and (parsed7.bytes[8] >> 6) == 0b10
    parsed6 = uuid.UUID(u6)
    assert parsed6.version == 6
    assert uuid_less(uuid7_at(1_000), uuid7_at(2_000))
    assert not uuid_less(uuid7_at(2_000), uuid7_at(1_000))
    assert normalize_uuid(u7.replace("-", "")) == u7
    assert normalize_uuid("not-a-uuid") is None
    assert normalize_uuid("") is None


def test_next_after_is_strict_successor() -> None:
    """next_after 严格大于入参并保留版本位；74 位尾部全满时进位到时间字段。"""
    base = uuid6_at(1_700_000_000_000)
    nxt = next_after(base)
    assert uuid_less(base, nxt) and uuid.UUID(nxt).version == 6
    full = bytearray(uuid.UUID(base).bytes)
    full[6] |= 0x0F
    full[7] = 0xFF
    full[8] = 0xBF
    full[9:16] = b"\xff" * 7
    full_text = str(uuid.UUID(bytes=bytes(full)))
    rolled = next_after(full_text)
    assert uuid_less(full_text, rolled) and uuid.UUID(rolled).version == 6
    assert (uuid.UUID(rolled).bytes[8] >> 6) == 0b10


# ---- serde / types / helpers ----


def test_serde_checkpoint_and_metadata_roundtrip() -> None:
    """Checkpoint/Metadata JSON 往返保留全部字段与二进制通道值。"""
    values = (
        ChannelValue("messages", EncodedValue("json", b"[1,2]")),
        ChannelValue("raw", EncodedValue("bin", b"\x00\xff")),
    )
    versions = (
        ChannelVersion("messages", 3),
        ChannelVersion("score", 1.5),
        ChannelVersion("note", "v1"),
    )
    original = Checkpoint(
        id="0190f000-0000-7000-8000-000000000000",
        ts="2026-12-20T00:00:00Z",
        channel_values=values,
        channel_versions=versions,
        updated_channels=("messages", "raw"),
    )
    decoded = decode_checkpoint(encode_checkpoint(original))
    assert decoded == original
    assert decode_blob(encode_blob(b"\x00\xff")) == b"\x00\xff"

    metadata = Metadata(origin=Origin.COPY, step=7, parents=(), run_id="run-1")
    assert decode_metadata(encode_metadata(metadata)) == metadata
    for origin in Origin:
        assert Origin.parse(origin.text()) is origin
    assert Origin.parse("unknown") is None
    with pytest.raises(InvalidEncoding):
        decode_metadata("{")
    with pytest.raises(InvalidEncoding):
        decode_checkpoint("not-json")


def test_write_sort_key_ordering() -> None:
    """写入排序：task_path 优先，其次 task_id，最后 idx。"""
    items = [
        writes_sort_key("b", "a", 0),
        writes_sort_key("a", "b", 1),
        writes_sort_key("a", "a", 2),
        writes_sort_key("a", "a", 1),
    ]
    assert write_sort_less_than(items[3], items[2])
    assert write_sort_less_than(items[2], items[1])
    assert write_sort_less_than(items[1], items[0])
    assert not write_sort_less_than(items[0], items[1])


def test_create_checkpoint_merges_channel_values_and_versions() -> None:
    """create_checkpoint 覆盖同名通道、保留旧通道、把 new_versions 记为 updated。"""
    previous = Checkpoint(
        channel_values=(ChannelValue("a", EncodedValue("utf8", b"one")),),
        channel_versions=(ChannelVersion("a", 1), ChannelVersion("b", 1)),
    )
    first = create_checkpoint(
        None,
        "id-1",
        "t1",
        (ChannelValue("a", EncodedValue("utf8", b"one")),),
        (ChannelVersion("a", 1), ChannelVersion("b", 1)),
    )
    assert first.updated_channels == ("a", "b")
    assert value_of(first, "a") is not None and value_of(first, "a").data == b"one"
    second = create_checkpoint(
        previous,
        "id-2",
        "t2",
        (ChannelValue("a", EncodedValue("utf8", b"two")), ChannelValue("c", EncodedValue("utf8", b"three"))),
        (ChannelVersion("a", 2), ChannelVersion("c", 1)),
    )
    assert [v.channel for v in second.channel_values] == ["a", "c"]
    assert value_of(second, "a").data == b"two"
    assert version_of(second, "b") == 1
    assert [v.channel for v in second.channel_versions] == ["a", "b", "c"]
    assert second.updated_channels == ("a", "c")
    assert empty_checkpoint("x").id == "x"
    assert empty_metadata(Origin.INPUT, 3).origin is Origin.INPUT


# ---- Store ----


def test_store_put_get_list_and_parent_chain(storage: Storage) -> None:
    """put/get_tuple/list：最新看 checkpoint_id，命名空间隔离，parent 只取 config，list 支持过滤与分页。"""
    store = Store(storage)
    first = store.put(
        Config(thread_id="thread-1"),
        Checkpoint(id=FIRST_ID, ts="2026-01-01T00:00:00Z"),
        Metadata(origin=Origin.INPUT, step=0),
    )
    assert first.checkpoint_id == FIRST_ID
    second = store.put(
        Config(thread_id="thread-1", checkpoint_id=FIRST_ID),
        Checkpoint(id=SECOND_ID, ts="2026-01-02T00:00:00Z"),
        Metadata(origin=Origin.STEP, step=1, run_id="r1"),
    )
    assert second.checkpoint_id == SECOND_ID
    store.put(
        Config(thread_id="thread-1"),
        Checkpoint(id=THIRD_ID),
        Metadata(origin=Origin.UPDATE, step=2),
    )
    store.put(Config(thread_id="other"), Checkpoint(id=FIRST_ID), Metadata(origin=Origin.INPUT))

    latest = store.get_tuple(Config(thread_id="thread-1"))
    assert latest is not None and latest.checkpoint.id == THIRD_ID
    second_entry = store.get_tuple(Config(thread_id="thread-1", checkpoint_id=SECOND_ID))
    assert second_entry is not None and second_entry.parent_config is not None
    assert second_entry.parent_config.checkpoint_id == FIRST_ID
    exact_first = store.get_tuple(Config(thread_id="thread-1", checkpoint_id=FIRST_ID))
    assert exact_first is not None and exact_first.parent_config is None
    assert store.get_tuple(Config(thread_id="thread-1", namespace="sub")) is None
    got = store.get(Config(thread_id="thread-1"))
    assert got is not None and got.id == THIRD_ID

    all_entries = store.list(Query(config=Config(thread_id="thread-1")))
    assert [e.checkpoint.id for e in all_entries] == [THIRD_ID, SECOND_ID, FIRST_ID]
    limited = store.list(Query(config=Config(thread_id="thread-1"), limit=2))
    assert [e.checkpoint.id for e in limited] == [THIRD_ID, SECOND_ID]
    filtered = store.list(Query(config=Config(thread_id="thread-1"), filter=Filter(origin=Origin.UPDATE)))
    assert [e.checkpoint.id for e in filtered] == [THIRD_ID]
    before = store.list(Query(config=Config(thread_id="thread-1"), before=Config(thread_id="thread-1", checkpoint_id=SECOND_ID)))
    assert [e.checkpoint.id for e in before] == [FIRST_ID]
    by_run = store.list(Query(config=Config(thread_id="thread-1"), filter=Filter(run_id="r1")))
    assert [e.checkpoint.id for e in by_run] == [SECOND_ID]


def test_store_put_writes_control_and_order(storage: Storage) -> None:
    """put：空 id 生成 UUID6；普通写入冲突忽略、控制写入覆盖、pending_writes 按路径排序。"""
    store = Store(storage)
    saved = store.put(
        Config(thread_id="t"),
        Checkpoint(),
        Metadata(),
    )
    checkpoint_id = saved.checkpoint_id
    assert checkpoint_id is not None and len(checkpoint_id) == 36 and checkpoint_id[14] == "6"
    config = Config(thread_id="t", checkpoint_id=checkpoint_id)

    batch1 = (
        WriteInput("value", EncodedValue("json", b'"first"')),
        WriteInput("interrupt", EncodedValue("json", b'"k1"')),
    )
    store.put_writes(config, batch1, "task-1", "b")
    batch2 = (
        WriteInput("value", EncodedValue("json", b'"second"')),
        WriteInput("interrupt", EncodedValue("json", b'"k2"')),
    )
    store.put_writes(config, batch2, "task-1", "b")
    other = (WriteInput("value", EncodedValue("json", b'"other"')),)
    store.put_writes(config, other, "task-0", "a")

    entry = store.get_tuple(Config(thread_id="t"))
    assert entry is not None and len(entry.pending_writes) == 3
    assert entry.pending_writes[0].task_id == "task-0"
    assert entry.pending_writes[1].channel == "interrupt"
    assert entry.pending_writes[1].value.data == b'"k2"'
    assert entry.pending_writes[2].channel == "value"
    assert entry.pending_writes[2].value.data == b'"first"'

    with pytest.raises(InvalidArgument):
        store.put_writes(Config(thread_id="t"), batch1, "task-x", "p")


def test_store_copy_and_delete_thread(storage: Storage) -> None:
    """copy_thread 复制整条线程与写入；delete_thread 只删源线程。"""
    store = Store(storage)
    store.put(Config(thread_id="source"), Checkpoint(id=FIRST_ID), Metadata(origin=Origin.INPUT))
    store.put_writes(Config(thread_id="source", checkpoint_id=FIRST_ID), (WriteInput("value", EncodedValue("json", b"1")),), "task", "p")
    store.copy_thread("source", "target")
    target = store.get_tuple(Config(thread_id="target"))
    assert target is not None and target.checkpoint.id == FIRST_ID and len(target.pending_writes) == 1
    store.delete_thread("source")
    assert store.get_tuple(Config(thread_id="source")) is None
    assert store.get_tuple(Config(thread_id="target")) is not None
    store.copy_thread("target", "target")
    assert store.get_tuple(Config(thread_id="target")) is not None


def test_store_next_version_and_delete_for_runs(storage: Storage) -> None:
    """getNextVersion 按版本类型递增；deleteForRuns 只删匹配 run 的快照与写入。"""
    store = Store(storage)
    assert store.get_next_version(None) == 1
    assert store.get_next_version(5) == 6
    assert store.get_next_version(1.5) == 2.5
    text = store.get_next_version("00000000000000000000000000000005.abcdef")
    assert isinstance(text, str) and len(text) == 49
    assert text.startswith("00000000000000000000000000000006")
    with pytest.raises(InvalidArgument):
        store.get_next_version("not-a-number")

    store.put(Config(thread_id="t"), Checkpoint(id=FIRST_ID), Metadata(run_id="r1"))
    store.put(Config(thread_id="t"), Checkpoint(id=SECOND_ID), Metadata(run_id="r2"))
    store.put(Config(thread_id="t"), Checkpoint(id=THIRD_ID), Metadata())
    writes = (WriteInput("value", EncodedValue("json", b"1")),)
    store.put_writes(Config(thread_id="t", checkpoint_id=FIRST_ID), writes, "task", "p")
    store.put_writes(Config(thread_id="t", checkpoint_id=SECOND_ID), writes, "task", "p")
    store.delete_for_runs(["r1"])
    assert store.get(Config(thread_id="t", checkpoint_id=FIRST_ID)) is None
    assert store.get(Config(thread_id="t", checkpoint_id=SECOND_ID)) is not None
    assert store.get(Config(thread_id="t", checkpoint_id=THIRD_ID)) is not None
    store.put(Config(thread_id="t"), Checkpoint(id=FIRST_ID), Metadata())
    restored = store.get_tuple(Config(thread_id="t", checkpoint_id=FIRST_ID))
    assert restored is not None and len(restored.pending_writes) == 0


def test_store_prune_keep_latest_and_delete(storage: Storage) -> None:
    """prune(keep_latest) 每命名空间留最新一帧，prune(delete) 全部删除，未点名线程不受影响。"""
    store = Store(storage)
    for checkpoint_id in (FIRST_ID, SECOND_ID, THIRD_ID):
        store.put(Config(thread_id="a"), Checkpoint(id=checkpoint_id), Metadata())
    for checkpoint_id in (FIRST_ID, SECOND_ID):
        store.put(Config(thread_id="a", namespace="sub"), Checkpoint(id=checkpoint_id), Metadata())
    store.put(Config(thread_id="b"), Checkpoint(id=FIRST_ID), Metadata())
    store.put_writes(Config(thread_id="a", checkpoint_id=FIRST_ID), (WriteInput("value", EncodedValue("json", b"1")),), "task", "p")

    store.prune(["a"], PruneStrategy.KEEP_LATEST)
    assert store.get(Config(thread_id="a", checkpoint_id=FIRST_ID)) is None
    assert store.get(Config(thread_id="a", checkpoint_id=SECOND_ID)) is None
    assert store.get(Config(thread_id="a", checkpoint_id=THIRD_ID)) is not None
    assert store.get(Config(thread_id="a", namespace="sub", checkpoint_id=FIRST_ID)) is None
    assert store.get(Config(thread_id="a", namespace="sub", checkpoint_id=SECOND_ID)) is not None
    assert store.get(Config(thread_id="b")) is not None

    store.prune(["a"], PruneStrategy.DELETE)
    assert store.list(Query(config=Config(thread_id="a"))) == []
    assert store.get(Config(thread_id="b")) is not None


# ---- Storage：uuid / rewind 0 / version / checkout / fork ----


def test_storage_record_uuid_roundtrip_and_archive(storage: Storage) -> None:
    """entries.uuid 落盘、加载与归档解档后保持不变。"""
    message_uuid = uuid7_at(1_700_000_000_000)
    storage.save_cwd(1, "/tmp/uuid")
    storage.append_turn(1, [Record(1, None, 1, Input("hi"), uuid=message_uuid)])
    loaded = storage.load_history(1)
    assert len(loaded) == 1 and loaded[0].uuid == message_uuid
    storage.set_archived(1, True)
    assert storage.db.query_one("SELECT COUNT(*) AS n FROM entries WHERE session_id = 1")["n"] == 0
    storage.set_archived(1, False)
    loaded = storage.load_history(1)
    assert len(loaded) == 1 and loaded[0].uuid == message_uuid


def test_storage_fork_checkout_and_version(storage: Storage) -> None:
    """fork_session 保留路径与兄弟分支，version_of 给出兄弟版本，checkout 可在分支间切换。"""
    storage.save_cwd(1, "/tmp/fork")
    storage.rename_session(1, "chat")
    storage.append_turn(
        1,
        [
            Record(1, None, 1, Input("a")),
            Record(2, 1, 1, Assistant("b")),
            Record(3, 2, 1, TurnEnd(Completed())),
        ],
    )
    storage.append_turn(
        1,
        [
            Record(4, 3, 2, Input("old")),
            Record(5, 4, 2, Assistant("old reply")),
            Record(6, 5, 2, TurnEnd(Completed())),
        ],
    )
    storage.rewind(1, 3, "rewind")
    storage.append_turn(
        1,
        [
            Record(7, 3, 3, Input("new")),
            Record(8, 7, 3, Assistant("new reply")),
            Record(9, 8, 3, TurnEnd(Completed())),
        ],
    )

    new_version = storage.version_of(1, 7, "input", 3)
    assert new_version is not None and (new_version.index, new_version.count, new_version.prev, new_version.next) == (1, 2, 4, None)
    old_version = storage.version_of(1, 4, "input", 3)
    assert old_version is not None and (old_version.index, old_version.count, old_version.prev, old_version.next) == (0, 2, None, 7)

    storage.fork_session(1, 2, None, None)
    forked = storage.load_history(2)
    assert len(forked) == 6 and forked[3].id == 7 and forked[3].part == Input("new")
    assert storage.version_of(2, 7, "input", 3).index == 1
    assert storage.version_of(2, 4, "input", 3).next == 7
    assert storage.next_ids(2).seq == 10
    summary = next(row for row in storage.list_sessions() if row.id == 2)
    assert summary.title == "chat (fork)"

    storage.checkout(2, 4, "branch")
    old_loaded = storage.load_history(2)
    assert len(old_loaded) == 6 and old_loaded[3].id == 4 and old_loaded[3].part == Input("old")
    storage.checkout(2, 7, "branch")
    assert storage.load_history(2)[3].part == Input("new")

    storage.fork_session(1, 3, 3, "snapshot")
    cutoff_loaded = storage.load_history(3)
    assert len(cutoff_loaded) == 3 and cutoff_loaded[-1].id == 3
    assert storage.version_of(3, 4, "input", 3) is None
    assert storage.next_ids(3).seq == 4

    storage.fork_session(1, 4, 0, "empty")
    assert storage.load_history(4) == []
    assert storage.next_ids(4).seq == 1


def test_storage_rewind_to_zero_and_root_siblings(storage: Storage) -> None:
    """rewind(0) 回到空会话；随后追加的是根级兄弟分支，可版本化并切回。"""
    storage.save_cwd(5, "/tmp/root")
    storage.append_turn(5, [Record(1, None, 1, Input("a")), Record(2, 1, 1, Assistant("b")), Record(3, 2, 1, TurnEnd(Completed()))])
    storage.rewind(5, 0, "rewind")
    assert storage.load_history(5) == []
    storage.append_turn(
        5,
        [
            Record(4, None, 2, Input("a2")),
            Record(5, 4, 2, Assistant("b2")),
            Record(6, 5, 2, TurnEnd(Completed())),
        ],
    )
    version = storage.version_of(5, 4, "input", None)
    assert version is not None and (version.index, version.count, version.prev, version.next) == (1, 2, 1, None)
    storage.checkout(5, 1, "branch")
    loaded = storage.load_history(5)
    assert len(loaded) == 3 and loaded[0].part == Input("a")


def test_storage_fork_rejects_archived_source(storage: Storage) -> None:
    """归档会话的 entries 在冷文件里，fork_session 拒绝它。"""
    storage.save_cwd(1, "/tmp/x")
    storage.append_turn(1, [Record(1, None, 1, Input("hi"))])
    storage.set_archived(1, True)
    with pytest.raises(InvalidHistory):
        storage.fork_session(1, 2, None, None)
