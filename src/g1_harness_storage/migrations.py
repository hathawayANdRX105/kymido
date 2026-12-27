"""Harness 私有 SQLite 的 schema 清单。

SQL 在 `migrations/` 目录；基线即最终形态，空库按顺序一次建成并记
`PRAGMA user_version = 12`。
"""

from __future__ import annotations

from pathlib import Path

SCHEMA_VERSION = 12

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

SESSIONS_SQL = (_MIGRATIONS_DIR / "0001_sessions.sql").read_text(encoding="utf-8")
SESSION_ARCHIVES_SQL = (_MIGRATIONS_DIR / "0002_session_archives.sql").read_text(encoding="utf-8")
CHECKPOINTS_SQL = (_MIGRATIONS_DIR / "0003_checkpoints.sql").read_text(encoding="utf-8")
SEGMENTS_SQL = (_MIGRATIONS_DIR / "0004_segments.sql").read_text(encoding="utf-8")
INTERNAL_TRANSCRIPTS_SQL = (_MIGRATIONS_DIR / "0005_internal_transcripts.sql").read_text(encoding="utf-8")
CONTEXT_SECTIONS_SQL = (_MIGRATIONS_DIR / "0006_context_sections.sql").read_text(encoding="utf-8")

BASELINE: tuple[str, ...] = (SESSIONS_SQL, SESSION_ARCHIVES_SQL, CHECKPOINTS_SQL, SEGMENTS_SQL, INTERNAL_TRANSCRIPTS_SQL, CONTEXT_SECTIONS_SQL)
