"""g3_migration：业务迁移账本的统一编排（幂等、账本、表结构）。"""

from __future__ import annotations

from pathlib import Path

from g0_core.db import Database
import g3_migration


def test_apply_is_idempotent_and_records_both_ledgers(tmp_path: Path) -> None:
    """重复 apply 不重跑 SQL：model_migrations 记 4 条、presets_migrations 记 4 条。"""
    db = Database.open(str(tmp_path / "models.db"))
    try:
        g3_migration.apply(db)
        g3_migration.apply(db)
        model_rows = db.query_one("SELECT COUNT(*) AS n FROM model_migrations")
        preset_rows = db.query_one("SELECT COUNT(*) AS n FROM presets_migrations")
        assert model_rows is not None and model_rows["n"] == 4
        assert preset_rows is not None and preset_rows["n"] == 4
    finally:
        db.close()


def test_apply_creates_all_business_tables(tmp_path: Path) -> None:
    """两个业务域的表都建立：渠道、模型、用量、探针与预设。"""
    db = Database.open(str(tmp_path / "models.db"))
    try:
        g3_migration.apply(db)
        tables = {row["name"] for row in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"channel", "api_models", "usage_logs", "monitor_history", "presets"} <= tables
        assert {"model_migrations", "presets_migrations"} <= tables
    finally:
        db.close()


def test_selected_domains_are_model_then_presets() -> None:
    """应用顺序固定：模型域在前，预设域在后。"""
    assert [domain.ledger for domain in g3_migration.SELECTED] == ["model_migrations", "presets_migrations"]
    assert len(g3_migration.SELECTED[0].migrations) == 4
    assert len(g3_migration.SELECTED[1].migrations) == 4


def test_kymido_header_preset_upgrades_empty_body(tmp_path: Path) -> None:
    """旧库的 Kymido 预设（0003 种的空对象）被 0004 就地升级为默认 UA。"""
    db = Database.open(str(tmp_path / "models.db"))
    try:
        g3_migration.apply(db)
        # 模拟 0003 时代的旧库：Kymido 预设内容是空对象。
        db.execute("UPDATE presets SET body = '{}' WHERE kind = 'channels.headers' AND name = 'Kymido'")
        # 只重放预设域迁移不会重跑已记录的版本；模拟升级要重建账本里的预设行。
        db.execute("DELETE FROM presets_migrations WHERE version = '0004_kymido_header_ua'")
        from g2_presets.migrations import MIGRATIONS as PRESET_MIGRATIONS

        from g0_core.migration import run_migrations

        run_migrations(
            "presets_migrations",
            db,
            [entry for entry in PRESET_MIGRATIONS if entry.version == "0004_kymido_header_ua"],
        )
        row = db.query_one(
            "SELECT body FROM presets WHERE kind = 'channels.headers' AND name = 'Kymido'",
        )
        assert row is not None and "kymido/0.1" in row["body"]
    finally:
        db.close()
