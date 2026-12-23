"""按业务账本逐条应用 SQL 迁移；版本账本由调用方命名。"""

from __future__ import annotations

from dataclasses import dataclass

from .db import Database


@dataclass(frozen=True, slots=True)
class Migration:
    """一个迁移：版本号与 SQL 文本。"""
    version: str
    sql: str


def run_migrations(ledger_table: str, db: Database, migrations: list[Migration]) -> None:
    """在账本表里记录已应用的版本；每个迁移的 SQL 与版本行在同一事务里。"""
    db.execute(f"CREATE TABLE IF NOT EXISTS {ledger_table} (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    for entry in migrations:
        row = db.query_one(f"SELECT 1 AS hit FROM {ledger_table} WHERE version = ?", (entry.version,))
        if row is not None:
            continue
        with db.transaction():
            _execute_statements(db, entry.sql)
            db.execute(
                f"INSERT INTO {ledger_table} (version, applied_at) VALUES (?, strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                (entry.version,),
            )


def _split_statements(sql: str) -> list[str]:
    """把迁移脚本按分号切分；忽略只有注释的空段。"""
    statements: list[str] = []
    for chunk in sql.split(";"):
        stripped = "\n".join(line for line in chunk.splitlines() if not line.strip().startswith("--")).strip()
        if stripped:
            statements.append(stripped)
    return statements


def _execute_statements(db: Database, sql: str) -> None:
    """在当前事务里执行迁移脚本里的每条语句。"""
    for statement in _split_statements(sql):
        db.execute(statement)
