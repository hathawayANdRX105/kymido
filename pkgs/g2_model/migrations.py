"""g2_model 的迁移清单：SQL 文件在 migrations/，版本号即文件名前缀。"""

from __future__ import annotations

from pathlib import Path

from g0_core.migration import Migration

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

MIGRATIONS: tuple[Migration, ...] = (
    Migration("0001_channel", (_MIGRATIONS_DIR / "0001_channel.sql").read_text(encoding="utf-8")),
    Migration("0002_models", (_MIGRATIONS_DIR / "0002_models.sql").read_text(encoding="utf-8")),
    Migration("0004_monitor", (_MIGRATIONS_DIR / "0004_monitor.sql").read_text(encoding="utf-8")),
    Migration("0005_prices", (_MIGRATIONS_DIR / "0005_prices.sql").read_text(encoding="utf-8")),
    Migration("0006_usage", (_MIGRATIONS_DIR / "0006_usage.sql").read_text(encoding="utf-8")),
)
