"""g1_harness_storage：Part 编解码、会话树、归档快照与存储生命周期。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from g0_core.harness_types.record import (
    Assistant,
    Cancelled,
    Completed,
    Failed,
    Final,
    FinalMissing,
    Input,
    MaxIters,
    Record,
    Reasoning,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Call as ToolCall
from g0_core.harness_types.tool_contract import Result as ToolResult
from g0_core.db import Database
from g1_harness_storage import archive, migrations
from g1_harness_storage.codec import decode_part, encode_part
from g1_harness_storage.storage import (
    RECENT_DIRS_LIMIT,
    DbSchemaMismatch,
    HistoryConflict,
    InvalidHistory,
    SessionFilter,
    SessionNotArchived,
    SessionNotFound,
    Storage,
)


def rec(id_: int, part: object, turn_id: int = 1, created_at: int = 0) -> Record:
    return Record(id=id_, parent_id=None if id_ == 1 else id_ - 1, turn_id=turn_id, part=part, created_at=created_at)  # type: ignore[arg-type]


@pytest.fixture
def storage(tmp_path: Path) -> Storage:
    s = Storage.open(str(tmp_path / "sessions.db"))
    try:
        yield s
    finally:
        s.close()


# ---- codec ----


def test_codec_tool_call_and_turn_end_failed_roundtrip() -> None:
    """tool_call / tool_result / turn_end(failed) 编解码往返一致。"""
    call = ToolCallPart(ToolCall("call_1", "read", '{"path":"a"}'))
    encoded = encode_part(call)
    assert encoded.kind == "tool_call"
    decoded = decode_part(encoded.kind, encoded.payload, encoded.tool_call_id)
    assert decoded == call

    end = TurnEnd(Failed("boom"))
    encoded = encode_part(end)
    decoded = decode_part(encoded.kind, encoded.payload, encoded.tool_call_id)
    assert decoded == end

    result = ToolResultPart(ToolResult("call_2", "out", True))
    encoded = encode_part(result)
    decoded = decode_part(encoded.kind, encoded.payload, encoded.tool_call_id)
    assert decoded == result


def test_codec_final_and_turn_end_final_missing_roundtrip() -> None:
    """final 与四种非错误 turn_end 状态往返一致。"""
    final = Final("the report")
    encoded = encode_part(final)
    assert encoded.kind == "final"
    assert decode_part(encoded.kind, encoded.payload, encoded.tool_call_id) == final
    for reason in (Completed(), Cancelled(), MaxIters(), FinalMissing()):
        encoded = encode_part(TurnEnd(reason))
        assert decode_part(encoded.kind, encoded.payload, encoded.tool_call_id) == TurnEnd(reason)


def test_codec_rejects_unknown_kind_and_bad_payload() -> None:
    """未知 kind、非法 JSON、缺 tool_call_id 都抛 InvalidHistory。"""
    with pytest.raises(InvalidHistory):
        decode_part("nope", "{}", None)
    with pytest.raises(InvalidHistory):
        decode_part("input", "not json", None)
    with pytest.raises(InvalidHistory):
        decode_part("tool_call", '{"name":"x","arguments":"{}"}', None)


# ---- append/load ----


def test_append_load_reasoning_roundtrip(storage: Storage) -> None:
    """append_turn 后 load_history 保留 reasoning 与 assistant 记录。"""
    storage.append_turn(
        1,
        [
            rec(1, Input("hi")),
            rec(2, Reasoning("think")),
            rec(3, Assistant("hello")),
            rec(4, TurnEnd(Completed())),
        ],
    )
    loaded = storage.load_history(1)
    assert len(loaded) == 4
    assert loaded[1].part == Reasoning("think")
    assert loaded[2].part == Assistant("hello")


def test_append_load_keeps_created_at(storage: Storage) -> None:
    """记录自带的 created_at 毫秒时间戳原样保留。"""
    storage.append_turn(
        1,
        [
            rec(1, Input("hi"), created_at=1_000),
            rec(2, Final("done"), created_at=2_000),
            rec(3, TurnEnd(Completed()), created_at=3_500),
        ],
    )
    loaded = storage.load_history(1)
    assert [r.created_at for r in loaded] == [1_000, 2_000, 3_500]


def test_append_load_summary_roundtrip(storage: Storage) -> None:
    """summary 检查点记录往返保留 until 与 text。"""
    storage.append_turn(1, [rec(1, Input("hi")), rec(2, Summary(1, "old")), rec(3, Input("next"))])
    loaded = storage.load_history(1)
    assert len(loaded) == 3
    assert loaded[1].part == Summary(1, "old")


def test_append_duplicate_raises_conflict(storage: Storage) -> None:
    """重复追加同一批 seq 抛 HistoryConflict。"""
    records = [rec(1, Input("hi")), rec(2, TurnEnd(Completed()))]
    storage.append_turn(4, records)
    with pytest.raises(HistoryConflict):
        storage.append_turn(4, records)


def test_append_broken_parent_chain_raises(storage: Storage) -> None:
    """parent_id 链断裂抛 InvalidHistory，不落半截数据。"""
    records = [
        Record(id=1, parent_id=None, turn_id=1, part=Input("hi")),
        Record(id=2, parent_id=99, turn_id=1, part=TurnEnd(Completed())),
    ]
    with pytest.raises(InvalidHistory):
        storage.append_turn(1, records)


def test_has_history_only_counts_entries(storage: Storage) -> None:
    """只有 entries 才算历史；仅有会话行返回 False。"""
    assert not storage.has_history(1)
    storage.save_cwd(1, "/tmp/empty")
    assert not storage.has_history(1)
    storage.append_turn(1, [rec(1, Input("hi"))])
    assert storage.has_history(1)
    assert not storage.has_history(2)


# ---- sessions listing ----


def test_list_sessions_orders_by_recent_activity(storage: Storage) -> None:
    """列表按置顶优先、最近活动倒序排列。"""
    storage.append_turn(3, [rec(1, Input("hi"))])
    storage.save_cwd(3, "/tmp/three")
    storage.append_turn(1, [rec(1, Input("hi"))])
    storage.save_cwd(1, "/tmp/one")
    storage.save_cwd(9, "/tmp/ghost")
    db = storage.db
    db.execute("UPDATE sessions SET last_active_at = 1000, updated_at = 1000 WHERE id = 1")
    db.execute("UPDATE sessions SET last_active_at = 2000, updated_at = 2000 WHERE id = 3")
    db.execute("UPDATE sessions SET updated_at = 500 WHERE id = 9")
    sessions = storage.list_sessions()
    assert [s.id for s in sessions] == [3, 1, 9]
    assert [s.cwd for s in sessions] == ["/tmp/three", "/tmp/one", "/tmp/ghost"]


def test_list_sessions_filters_archived_and_workspace(storage: Storage) -> None:
    """archived 与 workspace_id 过滤条件生效。"""
    for sid, cwd in ((1, "/tmp/alpha"), (2, "/tmp/beta")):
        storage.append_turn(sid, [rec(1, Input("hi"))])
        storage.save_cwd(sid, cwd)
    storage.set_archived(2, True)

    active = storage.list_sessions(SessionFilter(archived=False))
    assert [s.id for s in active] == [1]
    assert active[0].title is None and active[0].workspace_id is not None

    archived = storage.list_sessions(SessionFilter(archived=True))
    assert [s.id for s in archived] == [2]
    assert archived[0].archived

    in_workspace = storage.list_sessions(SessionFilter(workspace_id=archived[0].workspace_id))
    assert [s.id for s in in_workspace] == [2]


def test_list_sessions_save_cwd_overwrites_and_switches_workspace(storage: Storage) -> None:
    """save_cwd 覆盖旧值并切换到新工作区。"""
    storage.append_turn(1, [rec(1, Input("hi"))])
    storage.save_cwd(1, "/old")
    storage.save_cwd(1, "/new")
    sessions = storage.list_sessions()
    assert len(sessions) == 1 and sessions[0].cwd == "/new"


def test_list_sessions_empty(storage: Storage) -> None:
    """空库返回空列表。"""
    assert storage.list_sessions() == []


def test_history_survives_reopen(tmp_path: Path) -> None:
    """关闭并重新打开数据库后历史仍在。"""
    path = str(tmp_path / "sessions.db")
    s = Storage.open(path)
    s.append_turn(1, [rec(1, Input("persisted")), rec(2, TurnEnd(Completed()))])
    s.close()
    s = Storage.open(path)
    try:
        loaded = s.load_history(1)
        assert len(loaded) == 2 and loaded[0].part == Input("persisted")
    finally:
        s.close()


def test_rename_ack_pin_works(storage: Storage) -> None:
    """重命名（空标题清除）、置顶、acknowledge 与 last_stop 语义。"""
    storage.save_cwd(1, "/tmp/p")
    storage.rename_session(1, "My title")
    assert storage.list_sessions()[0].title == "My title"
    storage.rename_session(1, "")
    assert storage.list_sessions()[0].title is None
    storage.set_pinned(1, True)
    assert storage.list_sessions()[0].pinned_at is not None
    storage.set_pinned(1, False)
    assert storage.list_sessions()[0].pinned_at is None
    storage.append_turn(1, [rec(1, Input("x")), rec(2, TurnEnd(Completed()))])
    assert storage.list_sessions()[0].last_stop == "completed"
    storage.acknowledge_session(1)
    assert storage.list_sessions()[0].last_stop is None
    with pytest.raises(SessionNotFound):
        storage.rename_session(99, "x")


# ---- rewind ----


def test_rewind_moves_head_and_keeps_old_branch(storage: Storage) -> None:
    """rewind 把 head 退回旧节点，新分支从该点生长，旧分支仍在库里并写审计 marker。"""
    storage.append_turn(
        1,
        [rec(1, Input("a")), rec(2, Assistant("b")), rec(3, TurnEnd(Completed()))],
    )
    storage.append_turn(
        1,
        [
            Record(id=4, parent_id=3, turn_id=2, part=Input("old branch")),
            Record(id=5, parent_id=4, turn_id=2, part=TurnEnd(Completed())),
        ],
    )
    assert storage.rewind(1, 3, "rewind") == 2
    storage.append_turn(
        1,
        [
            Record(id=6, parent_id=3, turn_id=3, part=Input("new branch")),
            Record(id=7, parent_id=6, turn_id=3, part=TurnEnd(Completed())),
        ],
    )
    loaded = storage.load_history(1)
    assert len(loaded) == 5
    assert loaded[0].part == Input("a")
    assert loaded[3].part == Input("new branch") and loaded[3].id == 6
    ids = storage.next_ids(1)
    assert ids.seq == 8 and ids.turn == 4
    row = storage.db.query_one("SELECT COUNT(*) AS c FROM history_markers WHERE session_id = 1")
    assert row is not None and row["c"] == 1


def test_rewind_cutoff_off_path_raises(storage: Storage) -> None:
    """cutoff 不在当前路径上时 rewind 抛 InvalidHistory。"""
    storage.append_turn(1, [rec(1, Input("a")), rec(2, TurnEnd(Completed()))])
    storage.append_turn(1, [Record(id=3, parent_id=2, turn_id=2, part=Input("old"))])
    storage.rewind(1, 2, "rewind")
    with pytest.raises(InvalidHistory):
        storage.rewind(1, 3, "rewind")


def test_load_history_corrupt_payload_raises(storage: Storage) -> None:
    """entries.payload 损坏时 load_history 抛 InvalidHistory。"""
    storage.append_turn(1, [rec(1, Input("hi"))])
    storage.db.execute("UPDATE entries SET payload = 'not json' WHERE session_id = 1 AND seq = 1")
    with pytest.raises(InvalidHistory):
        storage.load_history(1)


def test_load_history_head_missing_raises(storage: Storage) -> None:
    """head_seq 指向不存在的条目时抛 InvalidHistory。"""
    storage.append_turn(1, [rec(1, Input("hi")), rec(2, TurnEnd(Completed()))])
    storage.db.execute("UPDATE sessions SET head_seq = 99 WHERE id = 1")
    with pytest.raises(InvalidHistory):
        storage.load_history(1)


# ---- archive ----


def test_archive_roundtrip_with_zstd(storage: Storage) -> None:
    """归档用 zstd 冷文件，元数据与 sha256 落表；unarchive 校验后原样恢复并删除冷文件。"""
    long = "x" * 4096
    storage.append_turn(
        1,
        [rec(1, Input("问题")), rec(2, Assistant(long)), rec(3, TurnEnd(Completed()))],
    )
    storage.save_cwd(1, "/tmp/archive-roundtrip")
    storage.set_archived(1, True)
    assert storage.session_archived(1)
    assert not storage.has_history(1)

    meta = storage.db.query_one(
        "SELECT codec, entry_count, raw_bytes, archived_bytes, file_path FROM session_archives WHERE session_id = 1"
    )
    assert meta is not None
    assert meta["codec"] == "zstd"
    assert meta["entry_count"] == 3
    assert meta["raw_bytes"] > len(long)
    assert meta["archived_bytes"] < len(long)
    cold_path = meta["file_path"]
    assert cold_path.endswith("1.jsonl.zst")
    assert os.path.exists(cold_path)

    storage.set_archived(1, True)  # 幂等

    storage.set_archived(1, False)
    assert not storage.session_archived(1)
    assert not os.path.exists(cold_path)
    row = storage.db.query_one("SELECT COUNT(*) AS c FROM session_archives WHERE session_id = 1")
    assert row is not None and row["c"] == 0
    loaded = storage.load_history(1)
    assert len(loaded) == 3
    assert loaded[0].part == Input("问题")
    assert loaded[1].part == Assistant(long)


def test_archive_corrupt_cold_file_raises(storage: Storage) -> None:
    """冷文件损坏或被篡改时 unarchive 抛 InvalidHistory。"""
    storage.append_turn(1, [rec(1, Input("hi"))])
    storage.save_cwd(1, "/tmp/archive-corrupt")
    storage.set_archived(1, True)
    meta = storage.db.query_one("SELECT file_path FROM session_archives WHERE session_id = 1")
    assert meta is not None
    Path(meta["file_path"]).write_bytes(b"corrupted-zst")
    with pytest.raises(InvalidHistory):
        storage.set_archived(1, False)


def test_delete_archived_session_removes_cold_file(storage: Storage) -> None:
    """删除已归档会话会连同冷文件与归档元数据一起删除。"""
    storage.append_turn(1, [rec(1, Input("hi"))])
    storage.save_cwd(1, "/tmp/archive-delete")
    storage.set_archived(1, True)
    meta = storage.db.query_one("SELECT file_path FROM session_archives WHERE session_id = 1")
    assert meta is not None
    storage.delete_session(1)
    assert not os.path.exists(meta["file_path"])
    row = storage.db.query_one("SELECT COUNT(*) AS c FROM session_archives")
    assert row is not None and row["c"] == 0


def test_delete_unarchived_session_raises(storage: Storage) -> None:
    """未归档会话拒绝删除（SessionNotArchived）。"""
    storage.append_turn(1, [rec(1, Input("hi"))])
    with pytest.raises(SessionNotArchived):
        storage.delete_session(1)


# ---- archive codec & schema ----


def test_archive_codec_roundtrip() -> None:
    """archive 的行分隔 JSON、zstd 压缩与 sha256 往返一致。"""
    entries = [archive.Entry(seq=1, parent_seq=None, kind="input", payload='{"text":"hi"}')]
    raw = archive.encode(entries)
    assert archive.decode(raw) == entries
    compressed = archive.compress(raw)
    assert archive.decompress(compressed) == raw
    assert archive.sha256_hex(raw) == archive.sha256_hex(raw)


def test_schema_mismatch_refused(tmp_path: Path) -> None:
    """user_version 不匹配时打开存储被拒绝（DbSchemaMismatch）。"""
    path = str(tmp_path / "bad.db")
    s = Storage.open(path)
    s.db.set_user_version(99)
    s.close()
    with pytest.raises(DbSchemaMismatch):
        Storage.open(path)


def test_workspaces_shared_by_same_directory(storage: Storage) -> None:
    """同一目录的不同写法归到同一工作区；已存在时保留原标题。"""
    storage.save_cwd(1, "/tmp/proj/../proj")
    storage.save_cwd(2, "/tmp/proj")
    ws = storage.list_workspaces()
    assert len(ws) == 1 and ws[0].path == "/tmp/proj"
    # 已存在的路径不改写标题；新路径使用传入标题。
    assert storage.ensure_workspace("/tmp/proj", "Custom").title == "proj"
    assert storage.ensure_workspace("/tmp/other", "Custom").title == "Custom"


# ---- internal_transcripts ----


def test_internal_transcript_roundtrip_including_failed(storage: Storage) -> None:
    """内部会话转录落库后按时间序读回；含失败结果的记录也能还原。

    与 entries 同构：kind/payload/tool_call_id 三列 JSON，decode_part 可解。
    """
    records = [
        rec(1, Assistant("thinking about the segment")),
        rec(2, ToolCallPart(ToolCall("tc1", "context", '{"action": "add_segment"}'))),
        rec(3, ToolResultPart(ToolResult("tc1", "context failed: seq 98 not in compactable range", True))),
    ]
    stamp = storage.add_internal_transcript(1, records)
    stamp2 = storage.add_internal_transcript(1, [rec(1, Assistant("retry"))])
    assert stamp2 > stamp  # transcript_id 自增，落库顺序即主键序

    rows = storage.load_internal_transcripts(1)
    assert len(rows) == 2 and rows[0].transcript_id < rows[1].transcript_id
    decoded = [decode_part(item["kind"], item["payload"], item["tool_call_id"]) for item in json.loads(rows[0].records)]
    assert isinstance(decoded[0], Assistant) and decoded[0].text == "thinking about the segment"
    assert isinstance(decoded[2], ToolResultPart)
    assert decoded[2].result.failed is True and "not in compactable range" in decoded[2].result.output
    # 其他会话无转录。
    assert storage.load_internal_transcripts(2) == []


# ---- 最近使用的目录 ----


def test_recent_dirs_roundtrip_order_dedupe_and_cap(storage: Storage) -> None:
    """确认顺序即返回顺序；重复抬顶；超出上限剪掉最旧的。"""
    storage.remember_recent_dir("/tmp/a")
    storage.remember_recent_dir("/tmp/b")
    storage.remember_recent_dir("/tmp/c")
    assert storage.list_recent_dirs() == ["/tmp/c", "/tmp/b", "/tmp/a"]
    # 重复确认抬到顶部，不产生重复行。
    storage.remember_recent_dir("/tmp/a")
    assert storage.list_recent_dirs() == ["/tmp/a", "/tmp/c", "/tmp/b"]
    # 写入超过上限时剪掉最旧的，最多留 RECENT_DIRS_LIMIT 条。
    for index in range(20):
        storage.remember_recent_dir(f"/tmp/gen{index}")
    paths = storage.list_recent_dirs()
    assert len(paths) == RECENT_DIRS_LIMIT
    assert paths[0] == "/tmp/gen19"


def test_recent_dirs_forget_only_removes_named(storage: Storage) -> None:
    """删除只影响目标路径；没在列表里的路径返回 False。"""
    storage.remember_recent_dir("/tmp/a")
    storage.remember_recent_dir("/tmp/b")
    assert storage.forget_recent_dir("/tmp/a") is True
    assert storage.list_recent_dirs() == ["/tmp/b"]
    assert storage.forget_recent_dir("/tmp/a") is False


def test_recent_dirs_survive_reopen(tmp_path: Path) -> None:
    """最近使用列表存在 sessions.db 里，重开后仍可读到。"""
    path = str(tmp_path / "sessions.db")
    first = Storage.open(path)
    first.remember_recent_dir("/tmp/saved")
    first.close()
    second = Storage.open(path)
    try:
        assert second.list_recent_dirs() == ["/tmp/saved"]
    finally:
        second.close()


def test_open_upgrades_baseline_db_to_current_schema(tmp_path: Path) -> None:
    """旧库（无 recent_dirs 表）打开时补新表并提版本号，已有数据不丢。"""
    path = str(tmp_path / "old.db")
    old = Database.open(path, synchronous_full=True)
    # 造一个旧版本库：跑掉 0007 之前的完整基线（0001–0006），版本记成 12。
    script = "\n".join(
        [
            "BEGIN IMMEDIATE;",
            migrations.SESSIONS_SQL,
            migrations.SESSION_ARCHIVES_SQL,
            migrations.CHECKPOINTS_SQL,
            migrations.SEGMENTS_SQL,
            migrations.INTERNAL_TRANSCRIPTS_SQL,
            migrations.CONTEXT_SECTIONS_SQL,
            "PRAGMA user_version = 12;",
            "COMMIT;",
        ]
    )
    old.execute_script(script)
    old.execute(
        "INSERT INTO workspaces (path, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("/tmp/legacy", "legacy", 1, 1),
    )
    assert old.user_version() == 12
    old.close()

    upgraded = Storage.open(path)
    try:
        assert upgraded.db.user_version() == migrations.SCHEMA_VERSION
        # 旧数据还在；新表可写可读。
        assert [ws.path for ws in upgraded.list_workspaces()] == ["/tmp/legacy"]
        upgraded.remember_recent_dir("/tmp/new")
        assert upgraded.list_recent_dirs() == ["/tmp/new"]
    finally:
        upgraded.close()
