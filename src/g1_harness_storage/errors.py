"""会话存储的共享异常类型。codec / tree / storage 都抛同一套类。"""

from __future__ import annotations


class StorageError(Exception):
    """会话存储错误基类。"""
    pass


class InvalidHistory(StorageError):
    """历史数据损坏或不合法（断链、缺失、畸形 payload）。"""
    pass


class HistoryConflict(StorageError):
    """追加的记录序号与库里的 next_seq 不一致。"""
    pass


class DbSchemaMismatch(StorageError):
    """数据库 user_version 与当前 schema 版本不匹配。"""
    pass


class SessionNotFound(StorageError):
    """会话不存在。"""
    pass


class SessionNotArchived(StorageError):
    """会话未归档（删除前必须先归档）。"""
    pass
