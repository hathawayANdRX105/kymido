"""g3_migration：业务迁移账本的统一编排（幂等、账本、表结构）。"""

from __future__ import annotations

from pathlib import Path

from g0_core.db import Database
import g3_migration


def test_apply_is_idempotent_and_records_both_ledgers(tmp_path: Path) -> None:
    """重复 apply 不重跑 SQL：model_migrations 记 5 条、presets_migrations 记 1 条。"""
    db = Database.open(str(tmp_path / "models.db"))
    try:
        g3_migration.apply(db)
        g3_migration.apply(db)
        model_rows = db.query_one("SELECT COUNT(*) AS n FROM model_migrations")
        preset_rows = db.query_one("SELECT COUNT(*) AS n FROM presets_migrations")
        assert model_rows is not None and model_rows["n"] == 5
        assert preset_rows is not None and preset_rows["n"] == 1
    finally:
        db.close()


def test_apply_creates_all_business_tables(tmp_path: Path) -> None:
    """两个业务域的表都建立：渠道、模型、价格、用量、探针与预设。"""
    db = Database.open(str(tmp_path / "models.db"))
    try:
        g3_migration.apply(db)
        tables = {row["name"] for row in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"channel", "api_models", "model_prices", "usage_logs", "monitor_history", "presets"} <= tables
        assert {"model_migrations", "presets_migrations"} <= tables
    finally:
        db.close()


def test_selected_domains_are_model_then_presets() -> None:
    """应用顺序固定：模型域在前，预设域在后。"""
    assert [domain.ledger for domain in g3_migration.SELECTED] == ["model_migrations", "presets_migrations"]
    assert len(g3_migration.SELECTED[0].migrations) == 5
    assert len(g3_migration.SELECTED[1].migrations) == 1
