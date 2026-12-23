"""Checkpoint 契约在 kymido SQLite 上的实现。

核心方法：put / get / get_tuple / list / put_writes / delete_thread / copy_thread；
另有版本生成与清理（delete_for_runs / prune）。
复用 `Storage` 的连接；事务边界由本模块控制。

不变量：
1. `(thread_id, namespace, checkpoint_id)` 三元组唯一。
2. 最新 = `checkpoint_id` 字典序最大，不看 ts。
3. `get_tuple` 返回的 `pending_writes` 按 `(task_path, task_id, idx)` 升序。
4. `parent_checkpoint_id` 由调用方 config 提供，服务端不推断。
5. 普通写入正序号冲突忽略，控制类写入负序号冲突覆盖。
"""

from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from ..storage import Storage
from .id import next_after, normalize_uuid, uuid6, uuid_less
from .serde import (
    decode_blob,
    encode_blob,
    decode_checkpoint,
    decode_metadata,
    encode_checkpoint,
    encode_metadata,
)
from .types import (
    ChannelVersion,
    Checkpoint,
    Config,
    EncodedValue,
    Entry,
    Metadata,
    Origin,
    Version,
    Write,
    WriteInput,
)

# 控制类通道：使用负序号，与普通写入的正序号隔开。
# 冲突时覆盖而不是忽略，保证同一控制点只保留最后一次状态。
CONTROL_WRITE_INDICES: dict[str, int] = {
    "error": -1,
    "scheduled": -2,
    "interrupt": -3,
    "resume": -4,
}

EntryList = list[Entry]


class InvalidArgument(Exception):
    """Checkpoint 存储参数非法。"""


class PruneStrategy(StrEnum):
    """清理策略：每个命名空间只留最新一帧，或全部删除。"""

    KEEP_LATEST = "keep_latest"
    DELETE = "delete"


@dataclass(frozen=True, slots=True)
class Filter:
    """元数据过滤条件；字段为 None 表示不限制。"""

    origin: Origin | None = None
    step: int | None = None
    run_id: str | None = None

    def matches(self, metadata: Metadata) -> bool:
        """元数据是否满足全部给定的过滤条件。"""
        if self.origin is not None and metadata.origin != self.origin:
            return False
        if self.step is not None and metadata.step != self.step:
            return False
        if self.run_id is not None and metadata.run_id != self.run_id:
            return False
        return True


@dataclass(frozen=True, slots=True)
class Query:
    """list 的查询条件；`config` 为 None 表示跨线程列举，`before` 只在同一线程/命名空间内截断。"""

    config: Config | None = None
    filter: Filter = field(default_factory=Filter)
    before: Config | None = None
    limit: int | None = None


class Store:
    """Checkpoint 存储：按线程/命名空间寻址的状态快照与中间写入。"""

    def __init__(self, storage: Storage) -> None:
        self.storage = storage
        self.db = storage.db

    def put(
        self,
        config: Config,
        checkpoint: Checkpoint,
        metadata: Metadata,
        new_versions: Sequence[ChannelVersion] = (),
    ) -> Config:
        """保存一帧快照并返回补全 checkpoint_id 的地址。

        `parent_checkpoint_id` 只取自调用方 config，服务端不推断。
        `new_versions` 只是外部实现的 blob 去重提示，本实现整帧存储，不需要它。
        """
        _ = new_versions
        checkpoint_id = checkpoint.id if checkpoint.id else _generate_id(config.checkpoint_id)
        checkpoint_text = encode_checkpoint(checkpoint)
        metadata_text = encode_metadata(metadata)
        with self.db.transaction():
            self.db.execute(
                "INSERT OR REPLACE INTO checkpoints "
                "(thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, format_version, ts, checkpoint, metadata) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    config.thread_id,
                    config.namespace,
                    checkpoint_id,
                    config.checkpoint_id,
                    checkpoint.format_version,
                    checkpoint.ts,
                    checkpoint_text,
                    metadata_text,
                ),
            )
        return Config(thread_id=config.thread_id, namespace=config.namespace, checkpoint_id=checkpoint_id)

    def get_tuple(self, config: Config) -> Entry | None:
        """取一帧：给了 checkpoint_id 就精确取，否则取该命名空间最新一帧。"""
        if config.checkpoint_id is not None:
            row = self.db.query_one(
                "SELECT thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, checkpoint, metadata "
                "FROM checkpoints WHERE thread_id = ?1 AND checkpoint_ns = ?2 AND checkpoint_id = ?3",
                (config.thread_id, config.namespace, config.checkpoint_id),
            )
        else:
            row = self.db.query_one(
                "SELECT thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, checkpoint, metadata "
                "FROM checkpoints WHERE thread_id = ?1 AND checkpoint_ns = ?2 "
                "ORDER BY checkpoint_id DESC LIMIT 1",
                (config.thread_id, config.namespace),
            )
        if row is None:
            return None
        return self._entry_from_row(row)

    def get(self, config: Config) -> Checkpoint | None:
        """只取快照本身（get_tuple 的投影）。"""
        entry = self.get_tuple(config)
        return None if entry is None else entry.checkpoint

    def list(self, query: Query | None = None) -> EntryList:
        """列举匹配的快照，按 (thread_id, namespace, checkpoint_id DESC) 排序。"""
        query = query if query is not None else Query()
        thread_filter = query.config.thread_id if query.config is not None else None
        namespace_filter = query.config.namespace if query.config is not None else None
        rows = self.db.query(
            "SELECT thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, checkpoint, metadata "
            "FROM checkpoints WHERE (?1 IS NULL OR thread_id = ?1) AND (?2 IS NULL OR checkpoint_ns = ?2) "
            "ORDER BY thread_id, checkpoint_ns, checkpoint_id DESC",
            (thread_filter, namespace_filter),
        )
        entries: list[Entry] = []
        for row in rows:
            thread_id = row["thread_id"]
            namespace = row["checkpoint_ns"]
            checkpoint_id = row["checkpoint_id"]
            if query.before is not None and query.before.checkpoint_id is not None:
                before = query.before
                if thread_id and before.thread_id and thread_id != before.thread_id:
                    continue
                if namespace != before.namespace:
                    continue
                if not (checkpoint_id < before.checkpoint_id):
                    continue
            entry = self._entry_from_row(row)
            if not query.filter.matches(entry.metadata):
                continue
            entries.append(entry)
            if query.limit is not None and len(entries) >= query.limit:
                break
        return entries

    def put_writes(
        self,
        config: Config,
        writes: Sequence[WriteInput],
        task_id: str,
        task_path: str = "",
    ) -> None:
        """保存一批中间写入。普通通道冲突忽略；控制类通道冲突覆盖。"""
        if config.checkpoint_id is None:
            raise InvalidArgument("checkpoint_id required")
        checkpoint_id = config.checkpoint_id
        with self.db.transaction():
            for position, write in enumerate(writes):
                control = CONTROL_WRITE_INDICES.get(write.channel)
                if control is not None:
                    idx = control
                else:
                    if position > 2**31 - 1:
                        raise InvalidArgument("write index out of range")
                    idx = position
                encoded = encode_blob(write.value.data)
                params = (
                    config.thread_id,
                    config.namespace,
                    checkpoint_id,
                    task_id,
                    task_path,
                    idx,
                    write.channel,
                    write.value.tag,
                    encoded,
                )
                if control is not None:
                    self.db.execute(
                        "INSERT INTO checkpoint_writes "
                        "(thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type, value) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(thread_id, checkpoint_ns, checkpoint_id, task_id, idx) DO UPDATE SET "
                        "task_path = excluded.task_path, channel = excluded.channel, "
                        "type = excluded.type, value = excluded.value",
                        params,
                    )
                else:
                    self.db.execute(
                        "INSERT OR IGNORE INTO checkpoint_writes "
                        "(thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type, value) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        params,
                    )

    def delete_thread(self, thread_id: str) -> None:
        """删除一个线程的全部快照与写入。"""
        with self.db.transaction():
            self.db.execute("DELETE FROM checkpoint_writes WHERE thread_id = ?", (thread_id,))
            self.db.execute("DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,))

    def copy_thread(self, source: str, target: str) -> None:
        """复制整条线程的快照与写入到另一个线程；目标已有同键行时覆盖。"""
        if source == target:
            return
        with self.db.transaction():
            self.db.execute(
                "INSERT OR REPLACE INTO checkpoints "
                "(thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, format_version, ts, checkpoint, metadata) "
                "SELECT ?1, checkpoint_ns, checkpoint_id, parent_checkpoint_id, format_version, ts, checkpoint, metadata "
                "FROM checkpoints WHERE thread_id = ?2",
                (target, source),
            )
            self.db.execute(
                "INSERT OR REPLACE INTO checkpoint_writes "
                "(thread_id, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type, value) "
                "SELECT ?1, checkpoint_ns, checkpoint_id, task_id, task_path, idx, channel, type, value "
                "FROM checkpoint_writes WHERE thread_id = ?2",
                (target, source),
            )

    def get_next_version(self, current: Version | None) -> Version:
        """生成通道的下一个版本。

        整数/浮点直接加一；文本版本按 `{整数前缀:0>32}.{随机后缀:0>16}` 生成，
        前缀保证单调；None 视为第一版，返回 1。
        """
        if current is None:
            return 1
        if isinstance(current, bool):
            raise InvalidArgument("invalid version")
        if isinstance(current, int):
            return current + 1
        if isinstance(current, float):
            return current + 1.0
        prefix = current.split(".", 1)[0]
        if not prefix.isdigit():
            raise InvalidArgument("invalid version")
        number = int(prefix, 10)
        fraction = secrets.randbits(64)
        return f"{number + 1:032d}.{fraction:016x}"

    def delete_for_runs(self, run_ids: Sequence[str]) -> None:
        """删除指定 run 产生过的全部快照与写入。"""
        if not run_ids:
            return
        wanted = set(run_ids)
        rows = self.db.query("SELECT thread_id, checkpoint_ns, checkpoint_id, metadata FROM checkpoints")
        keys: list[tuple[str, str, str]] = []
        for row in rows:
            metadata = decode_metadata(row["metadata"])
            if metadata.run_id is not None and metadata.run_id in wanted:
                keys.append((row["thread_id"], row["checkpoint_ns"], row["checkpoint_id"]))
        with self.db.transaction():
            for thread_id, namespace, checkpoint_id in keys:
                self.db.execute(
                    "DELETE FROM checkpoint_writes WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?",
                    (thread_id, namespace, checkpoint_id),
                )
                self.db.execute(
                    "DELETE FROM checkpoints WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?",
                    (thread_id, namespace, checkpoint_id),
                )

    def prune(self, thread_ids: Sequence[str], strategy: PruneStrategy) -> None:
        """清理线程：`KEEP_LATEST` 每个命名空间只留最新一帧，`DELETE` 全部删除。"""
        if not thread_ids:
            return
        with self.db.transaction():
            for thread_id in thread_ids:
                if strategy is PruneStrategy.DELETE:
                    self.db.execute("DELETE FROM checkpoint_writes WHERE thread_id = ?", (thread_id,))
                    self.db.execute("DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,))
                    continue
                heads = self.db.query(
                    "SELECT checkpoint_ns, MAX(checkpoint_id) AS head FROM checkpoints WHERE thread_id = ? GROUP BY checkpoint_ns",
                    (thread_id,),
                )
                for head in heads:
                    namespace = head["checkpoint_ns"]
                    checkpoint_id = head["head"]
                    self.db.execute(
                        "DELETE FROM checkpoint_writes WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id <> ?",
                        (thread_id, namespace, checkpoint_id),
                    )
                    self.db.execute(
                        "DELETE FROM checkpoints WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id <> ?",
                        (thread_id, namespace, checkpoint_id),
                    )

    # ---- 内部 ----
    def _entry_from_row(self, row: sqlite3.Row) -> Entry:
        thread_id = _field(row, "thread_id")
        namespace = _field(row, "checkpoint_ns")
        checkpoint_id = _field(row, "checkpoint_id")
        parent_id = row["parent_checkpoint_id"]
        if parent_id is not None and not isinstance(parent_id, str):
            raise InvalidArgument("invalid parent_checkpoint_id")
        checkpoint = decode_checkpoint(_field(row, "checkpoint"))
        metadata = decode_metadata(_field(row, "metadata"))
        parent_config = None
        if parent_id is not None:
            parent_config = Config(thread_id=thread_id, namespace=namespace, checkpoint_id=parent_id)
        writes = self._load_writes(thread_id, namespace, checkpoint_id)
        return Entry(
            config=Config(thread_id=thread_id, namespace=namespace, checkpoint_id=checkpoint_id),
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=writes,
        )

    def _load_writes(self, thread_id: str, namespace: str, checkpoint_id: str) -> tuple[Write, ...]:
        rows = self.db.query(
            "SELECT task_id, channel, type, value FROM checkpoint_writes "
            "WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ? "
            "ORDER BY task_path, task_id, idx",
            (thread_id, namespace, checkpoint_id),
        )
        return tuple(
            Write(
                task_id=row["task_id"],
                channel=row["channel"],
                value=EncodedValue(row["type"], decode_blob(row["value"])),
            )
            for row in rows
        )


def _field(row: sqlite3.Row, name: str) -> str:
    value = row[name]
    if not isinstance(value, str):
        raise InvalidArgument(f"invalid {name}")
    return value


def _generate_id(parent_text: str | None) -> str:
    """生成严格大于父帧的 checkpoint id。

    同一毫秒内的随机尾可能排在父帧之前，有限次重试后直接递增父帧尾部，
    保证父链与字典序一致。
    """
    parent = normalize_uuid(parent_text) if parent_text else None
    candidate = uuid6()
    if parent is not None:
        attempts = 0
        while not uuid_less(parent, candidate) and attempts < 16:
            candidate = uuid6()
            attempts += 1
        if not uuid_less(parent, candidate):
            candidate = next_after(parent)
    return candidate
