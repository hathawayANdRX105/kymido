"""SQLite 会话存储：`sessions` + `entries` + `history_markers` + `workspaces` + `segments`。

条目粒度沿用 `Part`：一个 `Part` 一行。`entries.parent_seq` 构成树，
`sessions.head_seq` 指向活动叶子；加载时从 head 回溯到根再反转。

压缩检查点仍是 `Summary`（`kind = "summary"`），`until` 按 `seq` 过滤；
记录只追加，不删除。`history_markers` 只审计 rewind，不参与加载。
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass

from g0_core.harness_types.record import Record, TurnEnd, stop_status
from g0_core.db import Database, DbError, now_ms

from . import archive, codec, migrations, tree
from .errors import (
    DbSchemaMismatch,
    HistoryConflict,
    InvalidHistory,
    SessionNotFound,
    SessionNotArchived,
)
from .tree import NextIds, Version, _to_i64, _to_u64

# 最近使用的目录最多保留几条（与前端 dir picker 的 RECENT_LIMIT 对齐）。
RECENT_DIRS_LIMIT = 8


@dataclass(frozen=True, slots=True)
class SessionSummary:
    """会话列表里的一行摘要。"""
    id: int
    cwd: str
    title: str | None = None
    archived: bool = False
    pinned_at: int | None = None
    last_active_at: int | None = None
    last_stop: str | None = None
    workspace_id: int | None = None


@dataclass(frozen=True, slots=True)
class SessionFilter:
    """会话列表过滤条件；None 表示不过滤。"""
    archived: bool | None = None
    workspace_id: int | None = None
    cwd: str | None = None


@dataclass(frozen=True, slots=True)
class WorkspaceInfo:
    """一个工作区：规范化目录路径与标题。"""
    id: int
    path: str
    title: str


@dataclass(frozen=True, slots=True)
class SegmentRow:
    """压缩分段表的一行：一个提交批内按 ordinal 排序的一条声明。"""
    segment_id: int
    ordinal: int
    item_type: str
    text: str
    until_id: int | None
    created_at: int


@dataclass(frozen=True, slots=True)
class InternalTranscriptRow:
    """内部压缩会话转录的一行：一次内部会话的全部 Record（JSON 序列化）。"""
    transcript_id: int
    session_id: int
    created_at: int
    records: str


@dataclass(frozen=True, slots=True)
class ContextSectionRow:
    """结构化上下文 section 的一行：一次检查点的某个 section 定稿与引用。"""
    session_id: int
    until_id: int
    section: str
    text: str
    refs: str
    created_at: int


class Storage:
    """会话存储：SQLite 连接上的全部历史读写与归档操作。"""
    def __init__(self, db: Database, archive_dir: str) -> None:
        self.db = db
        self.archive_dir = archive_dir

    # ---- 生命周期 ----
    @classmethod
    def open(cls, path: str) -> Storage:
        """打开（必要时建库）会话数据库并回填工作区。

        旧库（版本号更小）幂等补到当前 schema 后打开；版本号更大时抛 DbSchemaMismatch。
        """
        db = Database.open(path, synchronous_full=True)
        try:
            version = db.user_version()
            if version < migrations.SCHEMA_VERSION:
                # 空库（0）建基线；旧库补到当前（基线 SQL 全是幂等的
                # CREATE ... IF NOT EXISTS，重跑只补新对象，不动已有数据）。
                cls._upgrade(db, version)
            elif version > migrations.SCHEMA_VERSION:
                raise DbSchemaMismatch(f"schema version {version} != {migrations.SCHEMA_VERSION}")
            parent = os.path.dirname(path)
            archive_dir = os.path.join(parent, "archives") if parent else "archives"
            storage = cls(db, archive_dir)
            storage._backfill_workspaces()
            return storage
        except BaseException:
            db.close()
            raise

    @staticmethod
    def _upgrade(db: Database, from_version: int) -> None:
        """把库补到当前 schema：空库即建基线，旧库补新对象后提版本号。"""
        script = "\n".join(["BEGIN IMMEDIATE;", *migrations.BASELINE, f"PRAGMA user_version = {migrations.SCHEMA_VERSION};", "COMMIT;"])
        try:
            db.execute_script(script)
        except DbError as exc:
            db.rollback()
            raise DbSchemaMismatch(f"upgrade from {from_version} failed") from exc

    def close(self) -> None:
        """关闭底层连接。"""
        self.db.close()

    def _backfill_workspaces(self) -> None:
        rows = self.db.query("SELECT id, cwd FROM sessions WHERE workspace_id IS NULL AND cwd IS NOT NULL AND cwd <> ''")
        for row in rows:
            workspace_id = self._ensure_workspace_locked(row["cwd"], None)
            self.db.execute("UPDATE sessions SET workspace_id = ? WHERE id = ?", (workspace_id, int(row["id"])))

    # ---- 追加 / 加载 ----
    def append_turn(self, agent_id: int, records: list[Record]) -> None:
        """追加一个 turn 的记录：校验链、插入 entries、推进 head/next_seq。

        整个批次在一个事务里，失败时数据库保持追加前的状态。
        """
        if not records:
            return
        with self.db.transaction():
            self._ensure_session(agent_id)
            head = tree.read_head(self.db, agent_id)
            if head is None:
                raise InvalidHistory("missing head")
            expected = head.next_seq
            parent = head.seq
            for record in records:
                if record.id != expected:
                    raise HistoryConflict("record id out of sequence")
                if record.parent_id != parent:
                    raise InvalidHistory("broken parent chain")
                expected += 1
                parent = record.id

            for record in records:
                encoded = codec.encode_part(record.part)
                created = record.created_at if record.created_at > 0 else now_ms()
                self.db.execute(
                    "INSERT INTO entries (session_id, seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        _to_i64(agent_id),
                        _to_i64(record.id),
                        None if record.parent_id is None else _to_i64(record.parent_id),
                        head.branch,
                        _to_i64(head.epoch),
                        _to_i64(record.turn_id),
                        encoded.kind,
                        encoded.payload,
                        encoded.tool_call_id,
                        record.uuid,
                        created,
                    ),
                )

            last_stop: str | None = None
            last_part = records[-1].part
            if isinstance(last_part, TurnEnd):
                last_stop = stop_status(last_part.reason)
            stamp = now_ms()
            self.db.execute(
                "UPDATE sessions SET head_seq = ?, next_seq = ?, updated_at = ?, last_active_at = ?, "
                "last_stop = COALESCE(?, last_stop) WHERE id = ?",
                (None if parent is None else _to_i64(parent), _to_i64(expected), stamp, stamp, last_stop, _to_i64(agent_id)),
            )

    def load_history(self, agent_id: int) -> list[Record]:
        """从当前 head 回溯加载活动路径上的全部记录。"""
        return tree.load_history(self.db, agent_id)

    # ---- 会话元数据 ----
    def list_sessions(self, flt: SessionFilter | None = None) -> list[SessionSummary]:
        """列出会话摘要（置顶优先，其余按最近活动倒序）。"""
        flt = flt or SessionFilter()
        archived_param = None if flt.archived is None else (1 if flt.archived else 0)
        rows = self.db.query(
            "SELECT s.id, s.cwd, s.title, s.archived_at IS NOT NULL AS archived, "
            "s.last_active_at, s.last_stop, s.workspace_id, s.pinned_at "
            "FROM sessions s "
            "WHERE s.cwd IS NOT NULL AND s.cwd <> '' "
            "AND (?1 IS NULL OR (s.archived_at IS NOT NULL) = ?1) "
            "AND (?2 IS NULL OR s.workspace_id = ?2) "
            "AND (?3 IS NULL OR s.cwd = ?3) "
            "ORDER BY (s.pinned_at IS NULL) ASC, s.pinned_at DESC, COALESCE(s.last_active_at, s.updated_at) DESC, s.id DESC",
            (archived_param, None if flt.workspace_id is None else _to_i64(flt.workspace_id), flt.cwd),
        )
        return [
            SessionSummary(
                id=_to_u64(row["id"]),
                cwd=row["cwd"],
                title=row["title"],
                archived=bool(row["archived"]),
                pinned_at=None if row["pinned_at"] is None else int(row["pinned_at"]),
                last_active_at=None if row["last_active_at"] is None else int(row["last_active_at"]),
                last_stop=row["last_stop"],
                workspace_id=None if row["workspace_id"] is None else _to_u64(row["workspace_id"]),
            )
            for row in rows
        ]

    def rename_session(self, agent_id: int, title: str) -> None:
        """改会话标题；空标题表示清除。"""
        changes = self.db.execute(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
            (None if title == "" else title, now_ms(), _to_i64(agent_id)),
        )
        if changes == 0:
            raise SessionNotFound("session not found")

    def acknowledge_session(self, agent_id: int) -> None:
        """清除会话已读的终态（last_stop），侧边栏不再高亮。"""
        self.db.execute("UPDATE sessions SET last_stop = NULL WHERE id = ? AND last_stop IS NOT NULL", (_to_i64(agent_id),))

    def set_pinned(self, agent_id: int, pinned: bool) -> None:
        """置顶/取消置顶会话。"""
        changes = self.db.execute(
            "UPDATE sessions SET pinned_at = CASE WHEN ? THEN ? ELSE NULL END WHERE id = ?",
            (1 if pinned else 0, now_ms(), _to_i64(agent_id)),
        )
        if changes == 0:
            raise SessionNotFound("session not found")

    def session_archived(self, agent_id: int) -> bool:
        """会话是否已归档；会话不存在时抛 SessionNotFound。"""
        return self._archived_locked(agent_id)

    def set_archived(self, agent_id: int, archived: bool) -> None:
        """归档（entries 压成 zstd 冷文件）或恢复会话；幂等。"""
        currently = self._archived_locked(agent_id)
        if archived:
            if currently and self._snapshot_exists_locked(agent_id):
                return
            self._archive_locked(agent_id)
        else:
            if not currently:
                return
            self._unarchive_locked(agent_id)

    def delete_session(self, agent_id: int) -> None:
        """删除已归档会话（含 entries/history_markers，由外键级联）。未归档拒绝。"""
        if not self._archived_locked(agent_id):
            raise SessionNotArchived("session is not archived")
        row = self.db.query_one("SELECT file_path FROM session_archives WHERE session_id = ?", (_to_i64(agent_id),))
        cold_path = row["file_path"] if row is not None else None
        self.db.execute("DELETE FROM sessions WHERE id = ?", (_to_i64(agent_id),))
        if cold_path:
            try:
                os.unlink(cold_path)
            except OSError:
                pass

    # ---- 工作区 ----
    def ensure_workspace(self, path: str, title: str | None = None) -> WorkspaceInfo:
        """按路径登记/复用工作区并返回它。"""
        workspace_id = self._ensure_workspace_locked(path, title)
        return self._workspace_by_id_locked(workspace_id)

    def list_workspaces(self) -> list[WorkspaceInfo]:
        """列出全部工作区（最近更新优先）。"""
        rows = self.db.query("SELECT id, path, title FROM workspaces ORDER BY updated_at DESC, id DESC")
        return [WorkspaceInfo(id=_to_u64(row["id"]), path=row["path"], title=row["title"]) for row in rows]

    def _workspace_by_id_locked(self, workspace_id: int) -> WorkspaceInfo:
        row = self.db.query_one("SELECT path, title FROM workspaces WHERE id = ?", (_to_i64(workspace_id),))
        if row is None:
            raise SessionNotFound("workspace not found")
        return WorkspaceInfo(id=workspace_id, path=row["path"], title=row["title"])

    def _ensure_workspace_locked(self, path: str, title: str | None) -> int:
        canonical = os.path.normpath(path)
        resolved_title = title if title is not None else (os.path.basename(canonical) or canonical)
        stamp = now_ms()
        self.db.execute(
            "INSERT INTO workspaces (path, title, created_at, updated_at) VALUES (?, ?, ?, ?) ON CONFLICT(path) DO NOTHING",
            (canonical, resolved_title, stamp, stamp),
        )
        row = self.db.query_one("SELECT id FROM workspaces WHERE path = ?", (canonical,))
        if row is None:
            raise DbError("workspace insert failed")
        return int(row["id"])

    # ---- 最近使用的目录 ----
    def remember_recent_dir(self, path: str) -> None:
        """把目录抬到最近使用列表顶部；已有条目只刷新时间，不重复插入。

        同毫秒内的多次抬顶会撞在同一时间戳上，所以在事务里把 used_at
        抬到严格大于当前最大值，保证返回顺序就是“最近确认”顺序。
        每次写入后按 `used_at` 倒序截断，只保留最新的一批。
        """
        with self.db.transaction():
            row = self.db.query_one("SELECT MAX(used_at) AS max_used FROM recent_dirs")
            latest = 0 if row is None or row["max_used"] is None else int(row["max_used"])
            stamp = max(now_ms(), latest + 1)
            self.db.execute(
                "INSERT INTO recent_dirs (path, used_at, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT(path) DO UPDATE SET used_at = excluded.used_at",
                (path, stamp, stamp),
            )
            self.db.execute(
                "DELETE FROM recent_dirs WHERE path NOT IN ("
                "SELECT path FROM recent_dirs ORDER BY used_at DESC LIMIT ?)",
                (RECENT_DIRS_LIMIT,),
            )

    def list_recent_dirs(self, limit: int = RECENT_DIRS_LIMIT) -> list[str]:
        """最近使用的目录路径，最近使用优先。"""
        rows = self.db.query(
            "SELECT path FROM recent_dirs ORDER BY used_at DESC LIMIT ?",
            (limit,),
        )
        return [row["path"] for row in rows]

    def forget_recent_dir(self, path: str) -> bool:
        """从最近使用列表删掉一个目录；返回是否真的删到了行。"""
        return self.db.execute("DELETE FROM recent_dirs WHERE path = ?", (path,)) > 0

    def save_cwd(self, agent_id: int, cwd: str) -> None:
        """写入/替换会话工作目录并归属到对应工作区。"""
        workspace_id = self._ensure_workspace_locked(cwd, None)
        stamp = now_ms()
        self.db.execute(
            "INSERT INTO sessions (id, cwd, workspace_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET cwd = excluded.cwd, workspace_id = excluded.workspace_id, updated_at = excluded.updated_at",
            (_to_i64(agent_id), cwd, workspace_id, stamp, stamp),
        )

    def has_history(self, agent_id: int) -> bool:
        """该会话是否已有落盘条目（空会话行不算历史）。"""
        row = self.db.query_one("SELECT EXISTS(SELECT 1 FROM entries WHERE session_id = ?) AS present", (_to_i64(agent_id),))
        return bool(row and row["present"])

    def next_ids(self, agent_id: int) -> NextIds:
        """session 全局的下一个 seq 与 turn 号。"""
        return tree.next_ids(self.db, agent_id)

    # ---- 压缩分段（segments） ----
    def next_segment_id(self, agent_id: int) -> int:
        """该会话下一个提交批号：现有最大 segment_id + 1，从 1 起。"""
        rows = self.db.query(
            "SELECT COALESCE(MAX(segment_id), 0) AS max_id FROM segments WHERE session_id = ?",
            (_to_i64(agent_id),),
        )
        return int(rows[0]["max_id"]) + 1

    def append_segment(
        self,
        agent_id: int,
        segment_id: int,
        items: Sequence[tuple[str, str, int | None]],
    ) -> None:
        """写入一个提交批：items 是 (item_type, text, until_id) 序列。

        `until_id` 是该条目覆盖到的历史 seq（`until` 语义），None 表示无截止。
        整批一个事务；重复提交同一 segment_id 视为冲突（内部会话不应重复 commit）。
        """
        if not items:
            raise InvalidHistory("empty segment")
        with self.db.transaction():
            existing = self.db.query(
                "SELECT 1 FROM segments WHERE session_id = ? AND segment_id = ? LIMIT 1",
                (_to_i64(agent_id), _to_i64(segment_id)),
            )
            if existing:
                raise HistoryConflict("segment already committed")
            stamp = now_ms()
            for ordinal, (item_type, text, until_id) in enumerate(items):
                self.db.execute(
                    "INSERT INTO segments (session_id, segment_id, ordinal, item_type, text, until_id, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        _to_i64(agent_id),
                        _to_i64(segment_id),
                        ordinal,
                        item_type,
                        text,
                        None if until_id is None else _to_i64(until_id),
                        stamp,
                    ),
                )

    def load_segments(self, agent_id: int, segment_id: int | None = None) -> list[SegmentRow]:
        """读取压缩分段：默认全部提交批，指定 segment_id 时只读那批。"""
        if segment_id is None:
            rows = self.db.query(
                "SELECT segment_id, ordinal, item_type, text, until_id, created_at FROM segments "
                "WHERE session_id = ? ORDER BY segment_id, ordinal",
                (_to_i64(agent_id),),
            )
        else:
            rows = self.db.query(
                "SELECT segment_id, ordinal, item_type, text, until_id, created_at FROM segments "
                "WHERE session_id = ? AND segment_id = ? ORDER BY ordinal",
                (_to_i64(agent_id), _to_i64(segment_id)),
            )
        return [
            SegmentRow(
                segment_id=int(row["segment_id"]),
                ordinal=int(row["ordinal"]),
                item_type=str(row["item_type"]),
                text=str(row["text"]),
                until_id=None if row["until_id"] is None else int(row["until_id"]),
                created_at=int(row["created_at"]),
            )
            for row in rows
        ]

    # ---- 内部压缩会话转录（internal_transcripts） ----
    def add_internal_transcript(self, agent_id: int, records: Sequence[Record]) -> int:
        """落库一次内部压缩会话的全部 Record（无论该会话 commit 成败）。

        records 先按 codec 编码成 kind/payload/tool_call_id 三列再整体序列化
        为 JSON（与 entries 行同构，查回来能用 decode_part 还原）。返回本行
        transcript_id（自增主键，同一毫秒多次落库不冲突）。
        """
        stamp = now_ms()
        encoded = [
            {"kind": part.kind, "payload": part.payload, "tool_call_id": part.tool_call_id}
            for part in (codec.encode_part(record.part) for record in records)
        ]
        cursor = self.db.insert(
            "INSERT INTO internal_transcripts (session_id, created_at, records) VALUES (?, ?, ?)",
            (_to_i64(agent_id), stamp, json.dumps(encoded, ensure_ascii=False, separators=(",", ":"))),
        )
        return cursor

    def load_internal_transcripts(self, agent_id: int) -> list[InternalTranscriptRow]:
        """按时间序读回某会话的全部内部压缩会话转录（records 为 JSON 文本）。"""
        rows = self.db.query(
            "SELECT transcript_id, session_id, created_at, records FROM internal_transcripts "
            "WHERE session_id = ? ORDER BY transcript_id",
            (_to_i64(agent_id),),
        )
        return [
            InternalTranscriptRow(
                transcript_id=int(row["transcript_id"]),
                session_id=int(row["session_id"]),
                created_at=int(row["created_at"]),
                records=str(row["records"]),
            )
            for row in rows
        ]

    # ---- 结构化上下文 section（context_sections） ----
    def add_context_sections(
        self,
        agent_id: int,
        until_id: int,
        sections: Sequence[tuple[str, str, Sequence[tuple[str, int]]]],
    ) -> None:
        """落库一次压缩定稿的全部结构化 section（同一 until 整批覆盖）。

        sections 是 (section, text, refs) 序列，refs 是 (kind, id) 引用（已在
        写入时校验过，仅存库做查询/校验用，不进正文）。重放同一 until（幂等
        恢复）先删旧行再写。
        """
        stamp = now_ms()
        with self.db.transaction():
            self.db.execute(
                "DELETE FROM context_sections WHERE session_id = ? AND until_id = ?",
                (_to_i64(agent_id), _to_i64(until_id)),
            )
            for section, text, refs in sections:
                payload = json.dumps(
                    [{"kind": kind, "id": ref_id} for kind, ref_id in refs],
                    ensure_ascii=False, separators=(",", ":"),
                )
                self.db.execute(
                    "INSERT INTO context_sections (session_id, until_id, section, text, refs, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (_to_i64(agent_id), _to_i64(until_id), section, text, payload, stamp),
                )

    def load_context_sections(self, agent_id: int, until: int | None = None) -> list[ContextSectionRow]:
        """读回结构化 section：默认最新 until 的一批，指定 until 读那批。"""
        if until is None:
            latest = self.db.query_one(
                "SELECT MAX(until_id) AS latest FROM context_sections WHERE session_id = ?",
                (_to_i64(agent_id),),
            )
            if latest is None or latest["latest"] is None:
                return []
            until = int(latest["latest"])
        rows = self.db.query(
            "SELECT session_id, until_id, section, text, refs, created_at FROM context_sections "
            "WHERE session_id = ? AND until_id = ? ORDER BY section",
            (_to_i64(agent_id), _to_i64(until)),
        )
        return [
            ContextSectionRow(
                session_id=int(row["session_id"]),
                until_id=int(row["until_id"]),
                section=str(row["section"]),
                text=str(row["text"]),
                refs=str(row["refs"]),
                created_at=int(row["created_at"]),
            )
            for row in rows
        ]

    # ---- rewind / 分支 ----
    def rewind(self, agent_id: int, cutoff_seq: int, boundary: str) -> int:
        """把 head 退到 `cutoff_seq`（必须是当前路径上的条目），epoch+1 并写审计 marker。

        `cutoff_seq = 0` 表示回到空会话：head 清空，旧条目全部保留。
        """
        with self.db.transaction():
            head = tree.read_head(self.db, agent_id)
            if head is None:
                raise InvalidHistory("missing head")
            if cutoff_seq != 0:
                if head.seq is None:
                    raise InvalidHistory("missing head")
                if not tree.is_on_path(self.db, agent_id, head.seq, cutoff_seq):
                    raise InvalidHistory("cutoff not on path")
            new_epoch = head.epoch + 1
            stamp = now_ms()
            new_head = None if cutoff_seq == 0 else _to_i64(cutoff_seq)
            self.db.execute(
                "UPDATE sessions SET head_epoch = ?, head_seq = ?, updated_at = ? WHERE id = ?",
                (_to_i64(new_epoch), new_head, stamp, _to_i64(agent_id)),
            )
            self.db.execute(
                "INSERT INTO history_markers (session_id, branch_id, from_epoch, to_epoch, cutoff_seq, boundary, occurred_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (_to_i64(agent_id), head.branch, _to_i64(head.epoch), _to_i64(new_epoch), new_head, boundary, stamp),
            )
            # 压缩产物跟随回退：检查点在 cutoff 之后的 sections 不再可达，清掉
            # （segments 行保留——goal/focus 声明日志仍作为声明历史可查）。
            self.db.execute(
                "DELETE FROM context_sections WHERE session_id = ? AND until_id > ?",
                (_to_i64(agent_id), _to_i64(cutoff_seq)),
            )
            return new_epoch

    def version_of(self, agent_id: int, seq: int, kind: str, parent: int | None) -> Version | None:
        """分支点上的版本信息：同父同 kind 的兄弟；`kind` 用 entries.kind 的存储名。"""
        return tree.version_of(self.db, agent_id, seq, kind, parent)

    def checkout(self, agent_id: int, seq: int, boundary: str) -> int:
        """会话内切换分支：把 head 移到 `seq` 所在子树的叶子，epoch+1 并写审计 marker。

        与 rewind 不同，目标不要求在当前路径上；旧分支条目全部保留。
        """
        with self.db.transaction():
            leaf = tree.leaf_of(self.db, agent_id, seq)
            if leaf is None:
                raise InvalidHistory("entry not found")
            head = tree.read_head(self.db, agent_id)
            if head is None:
                raise InvalidHistory("missing head")
            if head.seq == leaf:
                return head.epoch
            new_epoch = head.epoch + 1
            stamp = now_ms()
            self.db.execute(
                "UPDATE sessions SET head_epoch = ?, head_seq = ?, updated_at = ? WHERE id = ?",
                (_to_i64(new_epoch), _to_i64(leaf), stamp, _to_i64(agent_id)),
            )
            self.db.execute(
                "INSERT INTO history_markers (session_id, branch_id, from_epoch, to_epoch, cutoff_seq, boundary, occurred_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (_to_i64(agent_id), head.branch, _to_i64(head.epoch), _to_i64(new_epoch), _to_i64(leaf), boundary, stamp),
            )
            return new_epoch

    def fork_session(self, source_id: int, target_id: int, cutoff_seq: int | None, title: str | None) -> None:
        """把 `source_id` 在 `cutoff_seq` 处的活动路径复制成新会话 `target_id`。

        条目保留原 seq/parent_seq（checkpoint 的 record_id 继续有效），同时复制路径上
        各分支点的兄弟子树，使分叉会话仍能通过版本翻页切回旧分支。`cutoff_seq` 省略时
        取当前 head；`cutoff_seq = 0` 分叉成空会话。源会话必须存在且未归档。
        """
        if source_id == target_id:
            raise InvalidHistory("cannot fork into itself")
        with self.db.transaction():
            head = tree.read_head(self.db, source_id)
            if head is None:
                raise SessionNotFound("session not found")
            cutoff = cutoff_seq if cutoff_seq is not None else (head.seq if head.seq is not None else 0)
            if cutoff != 0:
                if head.seq is None:
                    raise InvalidHistory("missing head")
                if not tree.is_on_path(self.db, source_id, head.seq, cutoff):
                    raise InvalidHistory("cutoff not on path")
            row = self.db.query_one("SELECT cwd, title, workspace_id, archived_at FROM sessions WHERE id = ?", (_to_i64(source_id),))
            if row is None:
                raise SessionNotFound("session not found")
            if row["archived_at"] is not None:
                raise InvalidHistory("source session is archived")
            source_title = row["title"]
            if title is not None:
                fork_title: str | None = None if title == "" else title
            elif isinstance(source_title, str) and source_title:
                fork_title = f"{source_title} (fork)"
            else:
                fork_title = None
            stamp = now_ms()
            self.db.execute(
                "INSERT INTO sessions (id, cwd, created_at, updated_at, head_branch, head_epoch, head_seq, next_seq, title, last_active_at, workspace_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    _to_i64(target_id),
                    row["cwd"],
                    stamp,
                    stamp,
                    head.branch,
                    _to_i64(head.epoch),
                    None if cutoff == 0 else _to_i64(cutoff),
                    _to_i64(cutoff + 1),
                    fork_title,
                    stamp,
                    None if row["workspace_id"] is None else _to_i64(int(row["workspace_id"])),
                ),
            )
            if cutoff != 0:
                self.db.execute(
                    "INSERT INTO entries "
                    "(session_id, seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at) "
                    "WITH RECURSIVE path(seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at) AS ("
                    " SELECT seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at"
                    " FROM entries WHERE session_id = ?1 AND seq = ?2"
                    " UNION ALL"
                    " SELECT e.seq, e.parent_seq, e.branch_id, e.epoch, e.turn_id, e.kind, e.payload, e.tool_call_id, e.uuid, e.created_at"
                    " FROM entries e JOIN path p ON e.session_id = ?1 AND e.seq = p.parent_seq"
                    ") SELECT ?3, seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at FROM path ORDER BY seq ASC",
                    (_to_i64(source_id), _to_i64(cutoff), _to_i64(target_id)),
                )
                self.db.execute(
                    "INSERT INTO entries "
                    "(session_id, seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at) "
                    "WITH RECURSIVE path(seq, parent_seq, kind) AS ("
                    " SELECT seq, parent_seq, kind FROM entries WHERE session_id = ?1 AND seq = ?2"
                    " UNION ALL"
                    " SELECT e.seq, e.parent_seq, e.kind FROM entries e JOIN path p ON e.session_id = ?1 AND e.seq = p.parent_seq"
                    "), siblings(seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at) AS ("
                    " SELECT e.seq, e.parent_seq, e.branch_id, e.epoch, e.turn_id, e.kind, e.payload, e.tool_call_id, e.uuid, e.created_at"
                    " FROM entries e JOIN path p ON e.session_id = ?1 AND e.kind = p.kind AND e.parent_seq IS p.parent_seq"
                    " WHERE NOT EXISTS (SELECT 1 FROM path x WHERE x.seq = e.seq)"
                    " UNION"
                    " SELECT e.seq, e.parent_seq, e.branch_id, e.epoch, e.turn_id, e.kind, e.payload, e.tool_call_id, e.uuid, e.created_at"
                    " FROM entries e JOIN siblings s ON e.session_id = ?1 AND e.parent_seq = s.seq"
                    ") SELECT ?3, seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at FROM siblings ORDER BY seq ASC",
                    (_to_i64(source_id), _to_i64(cutoff), _to_i64(target_id)),
                )
            self.db.execute(
                "UPDATE sessions SET next_seq = (SELECT COALESCE(MAX(seq), 0) + 1 FROM entries WHERE session_id = ?1) WHERE id = ?1",
                (_to_i64(target_id),),
            )

    # ---- 归档 ----
    def _archived_locked(self, agent_id: int) -> bool:
        row = self.db.query_one("SELECT archived_at IS NOT NULL AS archived FROM sessions WHERE id = ?", (_to_i64(agent_id),))
        if row is None:
            raise SessionNotFound("session not found")
        return bool(row["archived"])

    def _snapshot_exists_locked(self, agent_id: int) -> bool:
        row = self.db.query_one("SELECT EXISTS(SELECT 1 FROM session_archives WHERE session_id = ?) AS present", (_to_i64(agent_id),))
        return bool(row and row["present"])

    def _set_archived_flag_locked(self, agent_id: int, archived: bool) -> None:
        stamp = now_ms()
        changes = self.db.execute(
            "UPDATE sessions SET archived_at = CASE WHEN ? THEN ? ELSE NULL END, updated_at = ? WHERE id = ?",
            (1 if archived else 0, stamp, stamp, _to_i64(agent_id)),
        )
        if changes == 0:
            raise SessionNotFound("session not found")

    def _archive_locked(self, agent_id: int) -> None:
        with self.db.transaction():
            rows = self.db.query(
                "SELECT seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at "
                "FROM entries WHERE session_id = ? ORDER BY seq ASC",
                (_to_i64(agent_id),),
            )
            entries = [
                archive.Entry(
                    seq=_to_u64(row["seq"]),
                    parent_seq=None if row["parent_seq"] is None else _to_u64(row["parent_seq"]),
                    branch_id=row["branch_id"],
                    epoch=_to_u64(row["epoch"]),
                    turn_id=_to_u64(row["turn_id"]),
                    kind=row["kind"],
                    payload=row["payload"],
                    tool_call_id=row["tool_call_id"],
                    uuid=row["uuid"],
                    created_at=int(row["created_at"]),
                )
                for row in rows
            ]
            raw_json = archive.encode(entries)
            checksum = archive.sha256_hex(raw_json)
            compressed = archive.compress(raw_json)

            os.makedirs(self.archive_dir, exist_ok=True)
            cold_path = os.path.join(self.archive_dir, f"{agent_id}.jsonl.zst")
            tmp_path = f"{cold_path}.tmp"
            fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(fd, compressed)
            finally:
                os.close(fd)
            os.replace(tmp_path, cold_path)

            self.db.execute(
                "INSERT INTO session_archives "
                "(session_id, codec, entry_count, raw_bytes, archived_bytes, sha256, file_path, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(session_id) DO UPDATE SET codec = excluded.codec, entry_count = excluded.entry_count, "
                "raw_bytes = excluded.raw_bytes, archived_bytes = excluded.archived_bytes, sha256 = excluded.sha256, "
                "file_path = excluded.file_path, created_at = excluded.created_at",
                (
                    _to_i64(agent_id),
                    archive.CODEC,
                    len(entries),
                    len(raw_json.encode("utf-8")),
                    len(compressed),
                    checksum,
                    cold_path,
                    now_ms(),
                ),
            )
            # entries 之间有自引用外键：同一事务里一次删全部，检查推迟到 COMMIT。
            self.db.execute("PRAGMA defer_foreign_keys = ON")
            self.db.execute("DELETE FROM entries WHERE session_id = ?", (_to_i64(agent_id),))
            self._set_archived_flag_locked(agent_id, True)

    def _unarchive_locked(self, agent_id: int) -> None:
        cold_path: str | None = None
        with self.db.transaction():
            meta = self.db.query_one(
                "SELECT entry_count, sha256, file_path FROM session_archives WHERE session_id = ?", (_to_i64(agent_id),)
            )
            if meta is not None:
                cold_path = meta["file_path"]
                try:
                    with open(cold_path, "rb") as handle:
                        compressed = handle.read(archive.MAX_COMPRESSED_BYTES + 1)
                except OSError as exc:
                    raise InvalidHistory("cannot read archive file") from exc
                if len(compressed) > archive.MAX_COMPRESSED_BYTES:
                    raise InvalidHistory("archive file too large")
                try:
                    raw = archive.decompress(compressed)
                    restored = archive.decode(raw)
                except (archive.InvalidSnapshot, UnicodeDecodeError) as exc:
                    raise InvalidHistory("corrupt archive snapshot") from exc
                if archive.sha256_hex(raw) != meta["sha256"]:
                    raise InvalidHistory("archive checksum mismatch")
                if len(restored) != int(meta["entry_count"]):
                    raise InvalidHistory("archive count mismatch")
                self.db.execute("PRAGMA defer_foreign_keys = ON")
                for entry in restored:
                    self.db.execute(
                        "INSERT INTO entries (session_id, seq, parent_seq, branch_id, epoch, turn_id, kind, payload, tool_call_id, uuid, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            _to_i64(agent_id),
                            _to_i64(entry.seq),
                            None if entry.parent_seq is None else _to_i64(entry.parent_seq),
                            entry.branch_id,
                            _to_i64(entry.epoch),
                            _to_i64(entry.turn_id),
                            entry.kind,
                            entry.payload,
                            entry.tool_call_id,
                            entry.uuid,
                            entry.created_at,
                        ),
                    )
            self.db.execute("DELETE FROM session_archives WHERE session_id = ?", (_to_i64(agent_id),))
            self._set_archived_flag_locked(agent_id, False)
        if cold_path:
            try:
                os.unlink(cold_path)
            except OSError:
                pass

    # ---- 内部 ----
    def _ensure_session(self, agent_id: int) -> None:
        stamp = now_ms()
        self.db.execute(
            "INSERT INTO sessions (id, cwd, created_at, updated_at, head_branch, head_epoch, head_seq, next_seq) "
            "VALUES (?, NULL, ?, ?, 'main', 1, NULL, 1) ON CONFLICT(id) DO NOTHING",
            (_to_i64(agent_id), stamp, stamp),
        )
