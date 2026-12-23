"""会话树查询：head、活动路径、祖先判断、分支版本与全局 next id。

这里只做“读图”和分配；事务、schema、session 元数据、rewind 的写操作
都在 `storage.py`。
"""

from __future__ import annotations

from dataclasses import dataclass

from g0_core.harness_types.record import Record
from g0_core.db import Database

from . import codec
from .checkpoint.id import normalize_uuid
from .errors import InvalidHistory


@dataclass(frozen=True, slots=True)
class Head:
    """会话当前活动 head：分支、epoch、head_seq 与 next_seq。"""

    branch: str
    epoch: int
    seq: int | None
    next_seq: int


@dataclass(frozen=True, slots=True)
class NextIds:
    """session 全局下一个 seq 与 turn 号。"""

    seq: int
    turn: int


@dataclass(frozen=True, slots=True)
class Version:
    """一个分支点上的版本信息：同一父节点、同 kind 的兄弟条目。

    `index` 从 0 开始；`prev`/`next` 是相邻兄弟的 seq，供分支切换使用。
    """

    index: int
    count: int
    prev: int | None
    next: int | None


def _to_i64(value: int) -> int:
    if value > 2**63 - 1 or value < -(2**63):
        raise InvalidHistory("id out of range")
    return value


def _to_u64(value: int) -> int:
    if value < 0 or value > 2**63 - 1:
        raise InvalidHistory("id out of range")
    return value


def read_head(db: Database, session_id: int) -> Head | None:
    """没有 session 行时返回 None；空会话返回 seq=None。"""
    row = db.query_one("SELECT head_branch, head_epoch, head_seq, next_seq FROM sessions WHERE id = ?", (session_id,))
    if row is None:
        return None
    return Head(
        branch=row["head_branch"],
        epoch=_to_u64(row["head_epoch"]),
        seq=None if row["head_seq"] is None else _to_u64(row["head_seq"]),
        next_seq=_to_u64(row["next_seq"]),
    )


def load_history(db: Database, session_id: int) -> list[Record]:
    """从当前 head 回溯到根，按 seq 升序返回活动路径。"""
    head = read_head(db, session_id)
    if head is None or head.seq is None:
        return []
    head_seq = head.seq
    rows = db.query(
        "WITH RECURSIVE path(seq, parent_seq, turn_id, kind, payload, tool_call_id, uuid, created_at) AS ("
        " SELECT seq, parent_seq, turn_id, kind, payload, tool_call_id, uuid, created_at"
        " FROM entries WHERE session_id = ?1 AND seq = ?2"
        " UNION ALL"
        " SELECT e.seq, e.parent_seq, e.turn_id, e.kind, e.payload, e.tool_call_id, e.uuid, e.created_at"
        " FROM entries e JOIN path p ON e.session_id = ?1 AND e.seq = p.parent_seq"
        ") SELECT seq, parent_seq, turn_id, kind, payload, tool_call_id, uuid, created_at FROM path ORDER BY seq ASC",
        (session_id, head_seq),
    )
    records: list[Record] = []
    for row in rows:
        seq = _to_u64(row["seq"])
        parent = None if row["parent_seq"] is None else _to_u64(row["parent_seq"])
        turn = _to_u64(row["turn_id"])
        part = codec.decode_part(row["kind"], row["payload"], row["tool_call_id"])
        raw_uuid = row["uuid"]
        record_uuid = normalize_uuid(raw_uuid) if isinstance(raw_uuid, str) else None
        records.append(
            Record(id=seq, parent_id=parent, turn_id=turn, part=part, uuid=record_uuid, created_at=int(row["created_at"]))
        )
    if not records or records[0].parent_id is not None or records[-1].id != head_seq:
        raise InvalidHistory("broken path")
    for index in range(1, len(records)):
        if records[index].parent_id != records[index - 1].id:
            raise InvalidHistory("broken parent chain")
    return records


def is_on_path(db: Database, session_id: int, head_seq: int, cutoff_seq: int) -> bool:
    """cutoff_seq 是否在当前 head 到根的路径上。"""
    row = db.query_one(
        "WITH RECURSIVE path(seq, parent_seq) AS ("
        " SELECT seq, parent_seq FROM entries WHERE session_id = ?1 AND seq = ?2"
        " UNION ALL"
        " SELECT e.seq, e.parent_seq FROM entries e"
        " JOIN path p ON e.session_id = ?1 AND e.seq = p.parent_seq"
        ") SELECT 1 AS hit FROM path WHERE seq = ?3 LIMIT 1",
        (session_id, head_seq, cutoff_seq),
    )
    return row is not None


def version_of(
    db: Database,
    session_id: int,
    seq: int,
    kind: str,
    parent: int | None,
) -> Version | None:
    """`seq` 在其兄弟（同父同 kind、按 seq 升序）中的位置；条目不存在返回 None。"""
    rows = db.query(
        "SELECT seq FROM entries WHERE session_id = ?1 AND parent_seq IS ?2 AND kind = ?3 ORDER BY seq",
        (_to_i64(session_id), None if parent is None else _to_i64(parent), kind),
    )
    count = 0
    index: int | None = None
    prev: int | None = None
    next_seq: int | None = None
    for row in rows:
        sibling = _to_u64(row["seq"])
        if sibling == seq:
            index = count
        elif index is None:
            prev = sibling
        elif next_seq is None:
            next_seq = sibling
        count += 1
    if index is None:
        return None
    return Version(index=index, count=count, prev=prev, next=next_seq)


def leaf_of(db: Database, session_id: int, seq: int) -> int | None:
    """`seq` 所在子树里最大的 seq（该分支最新的叶子）；条目不存在返回 None。"""
    row = db.query_one(
        "WITH RECURSIVE sub(seq) AS ("
        " SELECT seq FROM entries WHERE session_id = ?1 AND seq = ?2"
        " UNION ALL"
        " SELECT e.seq FROM entries e JOIN sub s ON e.session_id = ?1 AND e.parent_seq = s.seq"
        ") SELECT MAX(seq) AS leaf FROM sub",
        (_to_i64(session_id), _to_i64(seq)),
    )
    if row is None or row["leaf"] is None:
        return None
    return _to_u64(row["leaf"])


def next_ids(db: Database, session_id: int) -> NextIds:
    """整个 session 的下一个 seq/turn。"""
    next_seq = 1
    row = db.query_one("SELECT next_seq FROM sessions WHERE id = ?", (session_id,))
    if row is not None:
        next_seq = _to_u64(row["next_seq"])
    agg = db.query_one(
        "SELECT COALESCE(MAX(seq), 0) AS max_seq, COALESCE(MAX(turn_id), 0) AS max_turn FROM entries WHERE session_id = ?",
        (session_id,),
    )
    max_seq = _to_u64(agg["max_seq"]) if agg is not None else 0
    max_turn = _to_u64(agg["max_turn"]) if agg is not None else 0
    return NextIds(seq=max(next_seq, max_seq + 1), turn=max_turn + 1)
