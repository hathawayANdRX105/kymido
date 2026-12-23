"""g2_presets 的迁移清单：SQL 文件在 migrations/，版本号即文件名前缀。"""

from __future__ import annotations

from pathlib import Path

from g0_core.migration import Migration

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

MIGRATIONS: tuple[Migration, ...] = (
    Migration("0001_presets", (_MIGRATIONS_DIR / "0001_presets.sql").read_text(encoding="utf-8")),
)
