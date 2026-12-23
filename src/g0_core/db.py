"""SQLite 存储层薄封装。

直接用标准库 `sqlite3`，只补充本项目的约定：打开时统一 PRAGMA、数据文件
0600 权限、毫秒时间戳与线程安全的事务上下文。
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class DbError(Exception):
    """数据库错误基类。"""
    pass


class DbOpenFailed(DbError):
    """打开连接或设置 PRAGMA 失败。"""
    pass


class DbExecFailed(DbError):
    """SQL 执行失败。"""
    pass


class DbBusy(DbError):
    """数据库被锁/忙（SQLITE_BUSY 类错误）。"""
    pass


def now_ms() -> int:
    """当前 UTC 毫秒时间戳（entries.created_at / sessions.updated_at 的单位）。"""
    return int(time.time() * 1000)


def _translate(exc: sqlite3.Error) -> DbError:
    text = str(exc).lower()
    if "locked" in text or "busy" in text:
        return DbBusy(str(exc))
    return DbExecFailed(str(exc))


class Database:
    """SQLite 连接 + 串行化事务。

    所有公开方法持有同一把可重入锁：调用方可以在 `transaction()` 内继续调用
    `execute`/`query`，事务边界始终落在这一条连接上。
    """

    def __init__(self, conn: sqlite3.Connection, path: str) -> None:
        self._conn = conn
        self.path = path
        self._lock = threading.RLock()

    @classmethod
    def open(
        cls,
        path: str,
        *,
        busy_timeout_ms: int = 5_000,
        synchronous_full: bool = True,
        foreign_keys: bool = True,
    ) -> Database:
        """打开（或创建）SQLite 文件：统一 PRAGMA、0600 权限。"""
        if path != ":memory:":
            try:
                target = Path(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch(exist_ok=True)
                target.chmod(0o600)
            except OSError as exc:
                raise DbOpenFailed(str(exc)) from exc
        try:
            conn = sqlite3.connect(
                path,
                timeout=busy_timeout_ms / 1000.0,
                isolation_level=None,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            if path != ":memory:":
                conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(f"PRAGMA synchronous = {'FULL' if synchronous_full else 'NORMAL'}")
            if foreign_keys:
                conn.execute("PRAGMA foreign_keys = ON")
            conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
        except sqlite3.Error as exc:
            raise DbOpenFailed(str(exc)) from exc
        return cls(conn, path)

    def close(self) -> None:
        """关闭连接。"""
        with self._lock:
            self._conn.close()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """执行单条写语句；返回受影响的 rowcount。"""
        with self._lock:
            try:
                cur = self._conn.execute(sql, tuple(params))
            except sqlite3.Error as exc:
                raise _translate(exc) from exc
            return cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        """执行 INSERT 并返回新行的 rowid（INTEGER PRIMARY KEY 即业务 key）。"""
        with self._lock:
            try:
                cur = self._conn.execute(sql, tuple(params))
            except sqlite3.Error as exc:
                raise _translate(exc) from exc
            return int(cur.lastrowid or 0)

    def execute_script(self, sql: str) -> None:
        """执行多语句脚本（建表、迁移等）。"""
        with self._lock:
            try:
                self._conn.executescript(sql)
            except sqlite3.Error as exc:
                raise _translate(exc) from exc

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        """执行查询并返回全部行。"""
        with self._lock:
            try:
                return list(self._conn.execute(sql, tuple(params)).fetchall())
            except sqlite3.Error as exc:
                raise _translate(exc) from exc

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        """执行查询并返回第一行；没有行返回 None。"""
        with self._lock:
            try:
                row: sqlite3.Row | None = self._conn.execute(sql, tuple(params)).fetchone()
                return row
            except sqlite3.Error as exc:
                raise _translate(exc) from exc

    def user_version(self) -> int:
        """读取 PRAGMA user_version（schema 版本）。"""
        row = self.query_one("PRAGMA user_version")
        return 0 if row is None else int(row[0])

    def set_user_version(self, version: int) -> None:
        """写入 PRAGMA user_version。"""
        # PRAGMA 不支持参数绑定；version 是内部整数。
        self.execute(f"PRAGMA user_version = {int(version)}")

    @contextmanager
    def transaction(self, *, immediate: bool = True) -> Generator[Database]:
        """事务上下文：正常退出提交，异常回滚。"""
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            except sqlite3.Error as exc:
                raise _translate(exc) from exc
            try:
                yield self
            except BaseException:
                self.rollback()
                raise
            else:
                try:
                    self._conn.execute("COMMIT")
                except sqlite3.Error as exc:
                    self.rollback()
                    raise _translate(exc) from exc

    def rollback(self) -> None:
        """回滚当前事务；没有事务时忽略。"""
        with self._lock:
            try:
                self._conn.rollback()
            except sqlite3.Error:
                pass
