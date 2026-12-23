"""迁移编排：业务域提供 SQL 与账本名，产品启动时在这里一次性应用。"""

from __future__ import annotations

from dataclasses import dataclass

from g0_core.db import Database
from g0_core.migration import Migration, run_migrations
from g2_model.migrations import MIGRATIONS as MODEL_MIGRATIONS
from g2_presets.migrations import MIGRATIONS as PRESET_MIGRATIONS

MODEL_LEDGER = "model_migrations"
PRESET_LEDGER = "presets_migrations"


@dataclass(frozen=True, slots=True)
class DomainMigrations:
    """一个业务域的迁移清单与它的账本表名。"""

    ledger: str
    migrations: tuple[Migration, ...]


# 应用顺序：模型域在前，预设域在后（与产品启动一致）。
SELECTED: tuple[DomainMigrations, ...] = (
    DomainMigrations(MODEL_LEDGER, MODEL_MIGRATIONS),
    DomainMigrations(PRESET_LEDGER, PRESET_MIGRATIONS),
)


def apply(db: Database) -> None:
    """应用全部选中业务的未执行迁移；所有业务成功后才允许产品开始接受请求。"""
    for domain in SELECTED:
        run_migrations(domain.ledger, db, list(domain.migrations))


def apply_domain(domain: DomainMigrations, db: Database) -> None:
    """单独应用一个业务域（测试与工具脚本用）。"""
    run_migrations(domain.ledger, db, list(domain.migrations))
