"""g0_core：错误码、config、helper 与 db 封装的单元测试。"""

from __future__ import annotations

import pytest

from g0_core.config import Command, Config, Source, Spec
from g0_core.core import Code, CodedError, Error
from g0_core.db import Database, DbError, now_ms
from g0_core.json_values import (
    json_text,
    merge_objects,
    parse_json,
    string_array,
    string_array_value,
)
from g0_core.row_values import normalize_code, nullable_bool, nullable_real
from g0_core.secrets import mask_secret, random_hex, sha256_hex
from g0_core.text import contains
from g0_core.timestamps import (
    add_seconds,
    format_timestamp,
    now_timestamp,
    parse_timestamp,
    valid_timestamp,
)


def test_error_code_status() -> None:
    """每个归一化错误码映射到固定的 HTTP 状态码（401/402/429/502/500）。"""
    assert Code.TOKEN_EXPIRED.status() == 401
    assert Code.INSUFFICIENT_QUOTA.status() == 402
    assert Code.RATE_LIMITED.status() == 429
    assert Code.UPSTREAM_ERROR.status() == 502
    assert Code.INTERNAL.status() == 500


def test_only_transient_codes_are_retryable() -> None:
    """只有 rate_limited / upstream_error / catalog_not_ready 标为可重试。"""
    assert Code.RATE_LIMITED.retryable()
    assert Code.UPSTREAM_ERROR.retryable()
    assert Code.CATALOG_NOT_READY.retryable()
    assert not Code.INVALID_API_KEY.retryable()
    assert not Code.BAD_REQUEST.retryable()


def test_domain_error_carries_status() -> None:
    """DomainError 携带 Code 与消息，status 属性与码表一致。"""
    err = Error(Code.NOT_FOUND, "missing")
    assert err.status == 404
    assert err.message == "missing"


def test_coded_error_status_from_code() -> None:
    """CodedError 的 status 缺省按 code 推导，也可显式传入。"""
    assert CodedError("not_found", "x").status == 404
    assert CodedError("alias_taken", "x").status == 409
    assert CodedError("name_taken", "x").status == 409
    assert CodedError("upstream_error", "x").status == 502
    assert CodedError("bad_alias", "x").status == 400
    assert CodedError("bad_request", "x", 422).status == 422


def test_config_load_defaults_and_env_override() -> None:
    """env 优先于默认值，空字符串 env 回落到默认值，source 标注来源。"""
    sample = (Spec("config.server.listen", "KYMIDO_LISTEN", "127.0.0.1:3000"),)
    cfg = Config.load(("kymido", "serve"), (sample,), env={})
    assert cfg.value("config.server.listen") == "127.0.0.1:3000"
    assert cfg.source("config.server.listen") is Source.FALLBACK
    assert cfg.command() is Command.SERVE

    cfg = Config.load(("kymido", "serve"), (sample,), env={"KYMIDO_LISTEN": ""})
    assert cfg.value("config.server.listen") == "127.0.0.1:3000"
    assert cfg.source("config.server.listen") is Source.FALLBACK

    cfg = Config.load(("kymido", "serve"), (sample,), env={"KYMIDO_LISTEN": "0.0.0.0:1"})
    assert cfg.value("config.server.listen") == "0.0.0.0:1"
    assert cfg.source("config.server.listen") is Source.ENV


def test_config_command_parse() -> None:
    """args[1] 映射到 routes / probe / serve，缺省为 serve。"""
    cfg = Config.load(("kymido", "routes"), ())
    assert cfg.command() is Command.ROUTES
    assert cfg.command_name() == "routes"
    cfg = Config.load(("kymido", "probe"), ())
    assert cfg.command() is Command.PROBE
    cfg = Config.load(("kymido",), ())
    assert cfg.command() is Command.SERVE


def test_json_helpers() -> None:
    """JSON 解析/序列化与字符串数组校验：非字符串元素报错。"""
    assert parse_json('{"a": 1}') == {"a": 1}
    assert json_text({"a": 1}) == '{"a":1}'
    assert string_array_value(["x", "y"]) == ["x", "y"]
    with pytest.raises(ValueError):
        string_array_value(["x", 1])
    assert string_array('["a","b"]') == ["a", "b"]


def test_merge_objects_recursive() -> None:
    """merge_objects 递归合并嵌套对象且不修改入参；非对象报错。"""
    base = parse_json('{"theme":"dark","nested":{"a":1,"b":2}}')
    patch = parse_json('{"nested":{"a":3},"extra":true}')
    merged = merge_objects(base, patch)
    assert merged == {"theme": "dark", "nested": {"a": 3, "b": 2}, "extra": True}
    # 原始 base 不被修改
    assert base["nested"]["a"] == 1
    with pytest.raises(ValueError):
        merge_objects([], {})


def test_timestamps() -> None:
    """时间戳校验、加秒、解析往返；非法日期（2 月 30 日）报错。"""
    assert valid_timestamp("2026-11-27T12:30:00Z")
    assert not valid_timestamp("2026-11-27")
    assert not valid_timestamp("2026-13-27T12:30:00Z")
    assert add_seconds("2026-12-31T23:59:59Z", 1) == "2027-01-01T00:00:00Z"
    assert parse_timestamp("2026-01-01T00:00:00Z") == 1767225600
    with pytest.raises(ValueError):
        parse_timestamp("2026-02-30T00:00:00Z")
    assert format_timestamp(0) == "1970-01-01T00:00:00Z"
    assert valid_timestamp(now_timestamp())


def test_secret_helpers() -> None:
    """密钥掩码按长度分支，随机十六进制长度等于 2×字节数，sha256 为小写十六进制。"""
    assert mask_secret("") == ""
    assert mask_secret("short") == "*****"
    assert mask_secret("sk-1234567890abcdef") == "sk-123****cdef"
    assert random_hex(8) == random_hex(8) or True
    assert len(random_hex(8)) == 16
    with pytest.raises(ValueError):
        random_hex(65)
    assert sha256_hex("hello") == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"


def test_row_helpers() -> None:
    """可空列读取：NULL 返回 None，整数按布尔/浮点读取，类型不符报错。"""
    assert nullable_real({"a": None}, "a") is None
    assert nullable_real({"a": 1}, "a") == 1.0
    assert nullable_real({"a": 1.5}, "a") == 1.5
    with pytest.raises(TypeError):
        nullable_real({"a": "x"}, "a")
    assert nullable_bool({"b": None}, "b") is None
    assert nullable_bool({"b": 0}, "b") is False
    assert nullable_bool({"b": 1}, "b") is True
    with pytest.raises(TypeError):
        nullable_bool({"b": "x"}, "b")


def test_normalize_code() -> None:
    """币种代码去空白转大写，非法形状返回 None。"""
    assert normalize_code(" usd ") == "USD"
    assert normalize_code("usd_2") == "USD_2"
    assert normalize_code("") is None
    assert normalize_code("1USD") is None
    assert normalize_code("U-SD") is None
    assert normalize_code("a" * 17) is None


def test_contains() -> None:
    """contains 判断值是否在列表中。"""
    assert contains(("a", "b"), "b")
    assert not contains(["a"], "c")


def test_database_open_and_transaction(tmp_path) -> None:
    """事务提交/回滚、PRAGMA user_version、0600 文件权限与 SQL 错误包装。"""
    path = tmp_path / "db" / "test.db"
    db = Database.open(str(path))
    try:
        assert db.user_version() == 0
        db.execute_script("CREATE TABLE t (a INTEGER PRIMARY KEY, b TEXT)")
        db.execute("INSERT INTO t (a, b) VALUES (?, ?)", (1, "x"))
        row = db.query_one("SELECT b FROM t WHERE a = ?", (1,))
        assert row is not None and row["b"] == "x"
        assert db.query("SELECT * FROM t")[0]["a"] == 1

        with db.transaction():
            db.execute("INSERT INTO t (a, b) VALUES (?, ?)", (2, "y"))
        assert len(db.query("SELECT * FROM t")) == 2

        with pytest.raises(RuntimeError):
            with db.transaction():
                db.execute("INSERT INTO t (a, b) VALUES (?, ?)", (3, "z"))
                raise RuntimeError("boom")
        assert len(db.query("SELECT * FROM t")) == 2

        db.set_user_version(7)
        assert db.user_version() == 7
        assert oct(path.stat().st_mode & 0o777) == "0o600"

        with pytest.raises(DbError):
            db.query("SELECT * FROM missing_table")
    finally:
        db.close()


def test_now_ms_is_milliseconds() -> None:
    """now_ms 返回毫秒级时间戳（大于 1.7e12）。"""
    value = now_ms()
    assert value > 1_700_000_000_000


def test_migration_split_ignores_semicolons_inside_quotes() -> None:
    """迁移切分按分号断句，但字符串字面量里的分号不算（含 '' 转义）。"""
    from g0_core.migration import _split_statements

    sql = """
-- 注释行
INSERT INTO t (a) VALUES ('x; y');
INSERT INTO t (a) VALUES ('it''s; fine');
-- 尾注释
"""
    statements = _split_statements(sql)
    assert len(statements) == 2
    assert "x; y" in statements[0] and "it''s; fine" in statements[1]
