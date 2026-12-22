"""会话树查询：head、活动路径、祖先判断与全局 next id。

这里只做“读图”和分配；事务、schema、session 元数据、rewind 的写操作
都在 `storage.py`。
"""

from __future__ import annotations

from dataclasses import dataclass

from g0_core.harness_types.record import Record
from g0_core.db import Database

from . import codec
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
        "WITH RECURSIVE path(seq, parent_seq, turn_id, kind, payload, tool_call_id, created_at) AS ("
        " SELECT seq, parent_seq, turn_id, kind, payload, tool_call_id, created_at"
        " FROM entries WHERE session_id = ?1 AND seq = ?2"
        " UNION ALL"
        " SELECT e.seq, e.parent_seq, e.turn_id, e.kind, e.payload, e.tool_call_id, e.created_at"
        " FROM entries e JOIN path p ON e.session_id = ?1 AND e.seq = p.parent_seq"
        ") SELECT seq, parent_seq, turn_id, kind, payload, tool_call_id, created_at FROM path ORDER BY seq ASC",
        (session_id, head_seq),
    )
    records: list[Record] = []
    for row in rows:
        seq = _to_u64(row["seq"])
        parent = None if row["parent_seq"] is None else _to_u64(row["parent_seq"])
        turn = _to_u64(row["turn_id"])
        part = codec.decode_part(row["kind"], row["payload"], row["tool_call_id"])
        records.append(Record(id=seq, parent_id=parent, turn_id=turn, part=part, created_at=int(row["created_at"])))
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
