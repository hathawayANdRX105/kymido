"""g3_config：进程、认证与 Harness 配置的聚合与 env 覆盖。"""

from __future__ import annotations

from g0_core.config import Source
from g3_config import load


def test_load_aggregates_groups_and_applies_env_override() -> None:
    """load 聚合进程/认证/Harness 配置，env 覆盖且空值回落默认。"""
    cfg = load(
        env={
            "KYMIDO_LISTEN": "0.0.0.0:9999",
            "KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS": "",
            "KYMIDO_HARNESS_OWNER_KEY": "owner-1",
        }
    )
    assert cfg.value("config.server.listen") == "0.0.0.0:9999"
    assert cfg.source("config.server.listen") is Source.ENV
    assert cfg.value("config.harness.owner_key") == "owner-1"
    assert cfg.value("config.harness.max_concurrent_sessions") == "128"
    assert cfg.value("config.harness.enabled") == "false"
    assert cfg.value("config.auth.jwt_secret") == ""
    assert cfg.value("config.paths.data_dir") == ".kymido"
    assert cfg.source("config.paths.data_dir") is Source.FALLBACK


def test_load_defaults_when_env_empty() -> None:
    """空环境使用全部默认值。"""
    cfg = load(env={})
    assert cfg.value("config.server.listen") == "127.0.0.1:3000"
    assert cfg.value("config.server.web_root") == "apps/mobile/web/dist"
    assert cfg.value("config.server.log_level") == "info"
    assert cfg.value("config.harness.cwd") == ""
    assert cfg.value("config.harness.preset") == ""
