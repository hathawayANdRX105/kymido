"""g2_model 的探活、用量、目录投影与上游探测服务测试。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from g0_core.db import Database
import g3_migration
from g2_model import (
    ChannelService,
    MonitorError,
    MonitorService,
    UsageError,
    UsageEvent,
    UsageService,
    load_catalog,
    normalize_days,
    record_usage_event,
)
from g1_model_request.protocol.ir import Protocol
from g1_model_request.protocol.registry import protocol_for_channel_type
from g2_model import upstream_probe as probe
from g0_core.catalog_types import BASELINE_GROUP
from g2_model.catalog import parse_channel_keys, parse_models, parse_settings


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database.open(str(tmp_path / "models.db"))
    g3_migration.apply(database)
    try:
        yield database
    finally:
        database.close()


# ---- upstream_probe ----


def test_protocol_and_urls() -> None:
    """协议归一化与 URL 拼接：去尾斜杠、/v1 结尾不重复拼。"""
    assert protocol_for_channel_type("") is Protocol.CHAT
    assert protocol_for_channel_type("openai") is Protocol.CHAT
    assert protocol_for_channel_type("openai-responses") is Protocol.RESPONSES
    assert protocol_for_channel_type("claude") is Protocol.MESSAGES
    assert protocol_for_channel_type("google") is Protocol.GEMINI
    assert protocol_for_channel_type("whatever") is Protocol.PASSTHROUGH

    assert probe.build_models_url("https://api.openai.com/v1/", Protocol.CHAT) == "https://api.openai.com/v1/models"
    assert probe.build_models_url("https://g.example", Protocol.GEMINI) == "https://g.example/v1beta/models"
    assert probe.build_probe_url("https://api.openai.com", Protocol.RESPONSES, "gpt-5") == "https://api.openai.com/v1/responses"
    assert probe.build_probe_url("https://api.anthropic.com", Protocol.MESSAGES, "claude-sonnet") == "https://api.anthropic.com/v1/messages"
    assert (
        probe.build_probe_url("https://generativelanguage.googleapis.com", Protocol.GEMINI, "gemini-2.5-pro")
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-pro:generateContent"
    )
    assert probe.build_probe_url("https://api.openai.com/v1", Protocol.CHAT, "m") == "https://api.openai.com/v1/chat/completions"


def test_parse_models_response_openai_and_gemini() -> None:
    """OpenAI 取 data[].id，Gemini 取 models[].name 并去掉 models/ 前缀。"""
    openai = probe.parse_models_response(Protocol.CHAT, b'{"data":[{"id":"gpt-4o"},{"id":"gpt-4o-mini"}]}')
    assert openai == ["gpt-4o", "gpt-4o-mini"]
    gemini = probe.parse_models_response(Protocol.GEMINI, b'{"models":[{"name":"models/gemini-2.5-pro"}]}')
    assert gemini == ["gemini-2.5-pro"]
    with pytest.raises(ValueError):
        probe.parse_models_response(Protocol.CHAT, b"not json")
    assert probe.parse_models_response(Protocol.CHAT, b'{"data":"nope"}') == []


def test_headers_from_settings_and_auth_override() -> None:
    """settings.headers 只取字符串值；自定义认证头覆盖派生头。"""
    assert probe.headers_from_settings(None) == []
    assert probe.headers_from_settings({"headers": {"X-A": "1", "X-B": 2}}) == [("X-A", "1")]
    default = probe.append_auth_and_custom_headers(Protocol.CHAT, "sk-1", [], include_content_type=True)
    assert default["authorization"] == "Bearer sk-1" and default["content-type"] == "application/json"
    anthropic = probe.append_auth_and_custom_headers(Protocol.MESSAGES, "sk-2", [], include_content_type=True)
    assert anthropic["x-api-key"] == "sk-2" and anthropic["anthropic-version"] == "2023-06-01"
    override = probe.append_auth_and_custom_headers(
        Protocol.CHAT, "sk-1", [("Authorization", "Bearer custom")], include_content_type=False
    )
    assert override == {"Authorization": "Bearer custom", "user-agent": "kymido/0.1"}


def test_probe_channel_reports_error_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """probe_channel 把非 2xx 映射为失败结果并截断错误体。"""

    def fake_http(method: str, url: str, headers: dict[str, str], payload: bytes | None, timeout: float) -> tuple[int, bytes]:
        assert method == "POST" and url.endswith("/chat/completions")
        return 500, b"boom" * 100

    monkeypatch.setattr(probe, "_http", fake_http)
    result = probe.probe_channel("openai", "https://x.example/v1", "k", "m", [])
    assert not result.ok and result.status_code == 500
    assert result.error_msg.startswith("HTTP 500: ") and result.error_msg.endswith("...")

    def fake_ok(method: str, url: str, headers: dict[str, str], payload: bytes | None, timeout: float) -> tuple[int, bytes]:
        return 200, b"{}"

    monkeypatch.setattr(probe, "_http", fake_ok)
    ok = probe.probe_channel("openai", "https://x.example/v1", "k", "m", [])
    assert ok.ok and ok.status_code == 200 and ok.error_msg == ""


def test_build_probe_payload_uses_custom_prompt() -> None:
    """prompt 原样发出，不设默认也不限制输出。"""
    import json as _json

    chat = probe.build_probe_payload(Protocol.CHAT, "m1", "回复：好")
    assert _json.loads(chat)["messages"][0]["content"] == "回复：好"
    responses = probe.build_probe_payload(Protocol.RESPONSES, "m1", "ping")
    assert _json.loads(responses)["input"] == "ping"
    gemini = probe.build_probe_payload(Protocol.GEMINI, "m1", "回复 pong")
    assert _json.loads(gemini)["contents"][0]["parts"][0]["text"] == "回复 pong"
    # 空 prompt 原样发出（无默认 hi），body 里不出现 max_tokens / maxOutputTokens。
    assert _json.loads(probe.build_probe_payload(Protocol.CHAT, "m1", ""))["messages"][0]["content"] == ""
    assert "max_tokens" not in _json.loads(chat)
    assert "maxOutputTokens" not in _json.loads(gemini)
    assert "max_output_tokens" not in _json.loads(responses)


def test_extract_reply_reads_each_protocol_family() -> None:
    """各协议族的测活响应都能取出模型回复文本。"""
    chat = '{"choices":[{"message":{"content":"你好"}}]}'.encode("utf-8")
    assert probe.extract_reply(Protocol.CHAT, chat) == "你好"
    messages = b'{"content":[{"type":"text","text":"pong"}]}'
    assert probe.extract_reply(Protocol.MESSAGES, messages) == "pong"
    gemini = b'{"candidates":[{"content":{"parts":[{"text":"a"},{"text":"b"}]}}]}'
    assert probe.extract_reply(Protocol.GEMINI, gemini) == "ab"
    responses = b'{"output":[{"type":"message","content":[{"type":"output_text","text":"ok"}]}]}'
    assert probe.extract_reply(Protocol.RESPONSES, responses) == "ok"
    assert probe.extract_reply(Protocol.CHAT, b"not json") == ""
    assert probe.extract_reply(Protocol.CHAT, b"{}") == ""


def test_probe_channel_returns_reply_on_success(monkeypatch: pytest.MonkeyPatch) -> None:
    """2xx 探活把模型回复带回来；失败时 reply 为空。"""
    seen: dict[str, Any] = {}

    def fake_ok(method: str, url: str, headers: dict[str, str], payload: bytes | None, timeout: float) -> tuple[int, bytes]:
        seen["body"] = payload
        return 200, b'{"choices":[{"message":{"content":"reply text"}}]}'

    monkeypatch.setattr(probe, "_http", fake_ok)
    ok = probe.probe_channel("openai", "https://x.example/v1", "k", "m", [], prompt="说点什么")
    assert ok.ok and ok.reply == "reply text"
    import json as _json

    assert _json.loads(seen["body"])["messages"][0]["content"] == "说点什么"

    def fake_err(method: str, url: str, headers: dict[str, str], payload: bytes | None, timeout: float) -> tuple[int, bytes]:
        return 401, b'{"error":"bad key"}'

    monkeypatch.setattr(probe, "_http", fake_err)
    failed = probe.probe_channel("openai", "https://x.example/v1", "k", "m", [])
    assert not failed.ok and failed.reply == ""


# ---- usage ----


def test_record_usage_event_writes_request_log(db: Database) -> None:
    """record_usage_event 把用量事件写入 usage_logs（只记 token 与耗时）。"""
    record_usage_event(
        db,
        UsageEvent("u1", "tok", "ch-a", "gpt-a", prompt_tokens=100, completion_tokens=50, duration_ms=400, first_token_ms=100, is_stream=True, status_code=200),
    )
    row = db.query_one("SELECT model, prompt, completion, total_tokens, is_stream FROM usage_logs")
    assert row is not None
    assert row["model"] == "gpt-a" and row["prompt"] == 100 and row["completion"] == 50
    assert row["total_tokens"] == 150 and row["is_stream"] == 1


def _seed_usage(db: Database, created_at: str) -> None:
    db.execute(
        "INSERT INTO usage_logs (user_key, token_key, channel_key, model, prompt, completion, cached_tokens, "
        "cache_creation_tokens, total_tokens, duration_ms, first_token_ms, is_stream, status_code, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, 400, 100, 1, 200, ?)",
        ("u1", "tok", "ch-a", "gpt-a", 10, 5, 15, created_at),
    )


def test_usage_trend_buckets_by_day_and_filters_window(db: Database) -> None:
    """trend 按天分桶、应用 [start, end] 窗口并返回 token 与请求数。日期相对今天：固定日期跨年后会滑出默认 30 天窗口。"""
    day = datetime.now(timezone.utc).date()
    older, newer = day - timedelta(days=3), day - timedelta(days=2)
    _seed_usage(db, f"{older}T10:00:00Z")
    _seed_usage(db, f"{newer}T10:00:00Z")
    svc = UsageService(db)
    items = svc.trend("day", f"{newer}T00:00:00Z", f"{newer}T23:59:59Z")
    assert len(items) == 1
    assert items[0]["bucket"] == str(newer) and items[0]["tokens"] == 15
    assert items[0]["calls"] == 1
    hourly = svc.trend("hour", f"{older}T00:00:00Z")
    assert hourly[0]["bucket"] == f"{older}T10:00:00Z"
    both = svc.trend("day")
    assert len(both) == 2


def test_usage_top_applies_window_and_rejects_bad_by(db: Database) -> None:
    """top 同时应用 start/end；by 只接受 user 或 model。日期相对今天，原因同上。"""
    day = datetime.now(timezone.utc).date()
    old, mid, new = day - timedelta(days=25), day - timedelta(days=24), day - timedelta(days=23)
    _seed_usage(db, f"{old}T10:00:00Z")
    _seed_usage(db, f"{new}T10:00:00Z")
    svc = UsageService(db)
    rows = svc.top("user", 50, f"{old}T00:00:00Z", f"{old}T23:59:59Z")
    assert len(rows) == 1 and rows[0]["tokens"] == 15 and rows[0]["name"] == "u1"
    assert svc.top("user", 50, f"{mid}T00:00:00Z", f"{mid}T23:59:59Z") == []
    with pytest.raises(UsageError) as exc:
        svc.top("channel")
    assert exc.value.code == "bad_request"
    by_model = svc.top("model", 50, None, f"{mid}T00:00:00Z")
    assert len(by_model) == 1 and by_model[0]["name"] == "gpt-a"


def test_usage_channel_stats_aggregates_per_channel(db: Database) -> None:
    """channel-stats 聚合每渠道用量并保留首字节调用数。"""
    _seed_usage(db, "2026-12-01T10:00:00Z")
    _seed_usage(db, "2026-12-02T10:00:00Z")
    rows = UsageService(db).channel_stats()
    assert len(rows) == 1
    row = rows[0]
    assert row["channel_key"] == "ch-a" and row["tokens"] == 30 and row["calls"] == 2
    assert row["first_token_calls"] == 2


# ---- monitor ----


def _channel(db: Database, **kwargs: Any) -> str:
    from g2_model import ChannelService

    body = {"name": "probe-me", "base_url": "https://x.example", **kwargs}
    return ChannelService(db).create(body).key


def test_monitor_availability_null_when_never_probed(db: Database) -> None:
    """从未探活的渠道仍出现在概览里，但指标为显式 null。"""
    key = _channel(db)
    svc = MonitorService(db)
    page = svc.availability(90, 1, 20)
    assert page["total"] == 1 and len(page["items"]) == 1
    item = page["items"][0]
    assert item["channel_key"] == key and item["total"] == 0 and item["ok_count"] == 0
    assert item["availability"] is None and item["avg_latency_ms"] is None
    one = svc.channel_availability(key, 90)
    assert one is not None and one["availability"] is None and one["avg_latency_ms"] is None
    hist = svc.history(key, 1, 30)
    assert hist["total"] == 0 and hist["items"] == []
    assert svc.channel_availability("missing", 90) is None


def test_monitor_history_ordering_and_no_duplicate_channels(db: Database) -> None:
    """同一时间戳的探活让渠道不重复；历史按 created_at 倒序、id 倒序。"""
    ch1 = _channel(db, name="one", base_url="https://one")
    ch2 = _channel(db, name="two", base_url="https://two")
    tied = "2999-01-01T00:00:00Z"
    for key, status, latency in ((ch1, "ok", 10), (ch1, "error", 20), (ch1, "ok", 30), (ch2, "ok", 40)):
        db.execute(
            "INSERT INTO monitor_history (channel_key, status, latency_ms, model, error_msg, created_at) VALUES (?, ?, ?, 'gpt-5', '', ?)",
            (key, status, latency, tied),
        )
    svc = MonitorService(db)
    page = svc.availability(90, 1, 20)
    assert page["total"] == 2 and len(page["items"]) == 2
    assert len({item["channel_key"] for item in page["items"]}) == 2

    one = svc.channel_availability(ch1, 90)
    assert one is not None and one["total"] == 3 and one["ok_count"] == 2
    assert one["availability"] == pytest.approx(2 / 3)

    hist = svc.history(ch1, 1, 30)
    assert hist["total"] == 3 and [item["id"] for item in hist["items"]] == ["3", "2", "1"]
    assert hist["items"][0]["ok"] and hist["items"][1]["error_kind"] == "error"
    p1 = svc.history(ch1, 1, 2)
    p2 = svc.history(ch1, 2, 2)
    assert [i["id"] for i in p1["items"]] == ["3", "2"]
    assert [i["id"] for i in p2["items"]] == ["1"]

    view = svc.channel_view(ch1, 90, 1, 30)
    assert view is not None and view["history_total"] == 3 and view["availability"]["total"] == 3
    assert svc.channel_view("missing", 90, 1, 30) is None


def test_monitor_probe_uses_channel_config_and_records(db: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    """手动探活按渠道配置（test_model/首个上游模型）选模型并记录结果。"""
    key = _channel(db, keys=["sk-1"], models=[{"alias": "pub", "upstream": "real"}], test_model="claude-real")
    captured: dict[str, Any] = {}

    def fake_probe(channel_type, base_url, api_key, model, custom_headers, timeout=15.0, prompt=""):
        captured.update(dict(channel_type=channel_type, base_url=base_url, api_key=api_key, model=model, prompt=prompt))
        return probe.ProbeResult(True, 200, 42, "", model)

    monkeypatch.setattr("g2_model.monitor_service.probe_channel", fake_probe)
    result = MonitorService(db).probe(key)
    assert result.ok and result.status == "ok" and result.latency_ms == 42
    assert captured["model"] == "claude-real" and captured["api_key"] == "sk-1"
    assert captured["prompt"] == ""  # 未指定 prompt 时空串原样发出（无内置默认）
    history = MonitorService(db).history(key, 1, 30)
    assert history["total"] == 1 and history["items"][0]["status"] == "ok"

    MonitorService(db).probe(key, None, "自定义测活 prompt")
    assert captured["prompt"] == "自定义测活 prompt"

    with pytest.raises(MonitorError) as missing:
        MonitorService(db).probe("missing")
    assert missing.value.code == "not_found"

    no_model_key = _channel(db, name="empty", base_url="https://e", keys=["k"], models=[])
    with pytest.raises(MonitorError) as bad:
        MonitorService(db).probe(no_model_key)
    assert bad.value.code == "bad_request"


def test_monitor_probe_credentials_does_not_record(db: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    """用表单当前值测活：不写渠道历史，缺 base_url/model 报 bad_request。"""
    captured: dict[str, Any] = {}

    def fake_probe(channel_type, base_url, api_key, model, custom_headers, timeout=15.0, prompt=""):
        captured.update(dict(channel_type=channel_type, base_url=base_url, api_key=api_key, model=model, headers=custom_headers, prompt=prompt))
        return probe.ProbeResult(True, 200, 18, "", model)

    monkeypatch.setattr("g2_model.monitor_service.probe_channel", fake_probe)
    result = MonitorService(db).probe_credentials("openai", "https://x.example", "sk", "m1", {"headers": {"X-A": "1"}}, "选我")
    assert result.ok and result.latency_ms == 18 and result.model == "m1"
    assert captured["base_url"] == "https://x.example" and captured["api_key"] == "sk"
    assert captured["headers"] == [("X-A", "1")] and captured["prompt"] == "选我"
    history_rows = db.query("SELECT COUNT(*) AS n FROM monitor_history")
    assert history_rows[0]["n"] == 0

    with pytest.raises(MonitorError) as missing_base:
        MonitorService(db).probe_credentials("openai", "", "sk", "m1")
    assert missing_base.value.code == "bad_request"
    with pytest.raises(MonitorError) as missing_model:
        MonitorService(db).probe_credentials("openai", "https://x.example", "sk", None)
    assert missing_model.value.code == "bad_request"


def test_normalize_days_bounds() -> None:
    """days 缺省/非法/非正数 → 90，上限 365。"""
    assert normalize_days(None) == 90
    assert normalize_days("abc") == 90
    assert normalize_days("0") == 90
    assert normalize_days("-5") == 90
    assert normalize_days("7") == 7
    assert normalize_days("9999") == 365


# ---- catalog ----


def test_parse_models_helpers() -> None:
    """parse_models 兼容旧字符串与 {alias, upstream} 对象，畸形项跳过。"""
    text = '["gpt-legacy",{"alias":"gpt-alias"},{"alias":"gpt-null","upstream":null},{"alias":"gpt-mapped","upstream":"provider"},{"alias":42},false,{"upstream":"orphan"}]'
    models = parse_models(text)
    assert [(m.alias, m.upstream) for m in models] == [
        ("gpt-legacy", "gpt-legacy"),
        ("gpt-alias", "gpt-alias"),
        ("gpt-null", "gpt-null"),
        ("gpt-mapped", "provider"),
    ]
    assert parse_models("not json") == []
    keys = parse_channel_keys('["sk-a","sk-b"]')
    assert [(k.index, k.secret) for k in keys] == [(0, "sk-a"), (1, "sk-b")]
    settings = parse_settings('{"priority": 5, "max_concurrency": 8, "headers": {"X-Test": "yes"}}')
    assert settings.priority == 5 and settings.max_concurrency == 8 and settings.headers == {"X-Test": "yes"}


def test_catalog_expands_channels(db: Database) -> None:
    """目录加载：渠道展开单位为路由单元、禁用渠道跳过。"""
    db.execute(
        "INSERT INTO channel (name, channel_type, base_url, keys, models, weight, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
        ("Primary", "openai-responses", "https://up.example/v1", '["sk-a","sk-b"]', '[{"alias":"gpt-public","upstream":"gpt-real"},"plain-model"]', 5, 1),
    )
    db.execute(
        "INSERT INTO channel (name, channel_type, base_url, keys, models, weight, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
        ("Disabled", "openai", "https://off.example/v1", '["sk-x"]', '["gpt-public"]', 9, 0),
    )
    catalog = load_catalog(db)
    assert len(catalog.channels) == 1 and catalog.channels[0].name == "Primary"
    assert catalog.channels[0].provider_type == "openai-responses"
    assert len(catalog.channels[0].keys) == 2
    assert len(catalog.units) == 4
    for unit in catalog.units:
        assert unit.group == BASELINE_GROUP and unit.status == 1 and unit.weight == 5
        assert unit.layer_strategy == ""
    assert {unit.key_index for unit in catalog.units} == {0, 1}


def test_catalog_alias_routing_replaces_channel_units(db: Database) -> None:
    """别名路由替换渠道默认单元并投影分层策略与层边界。"""
    db.execute(
        "INSERT INTO channel (name, channel_type, base_url, keys, models, weight, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
        ("Primary", "openai", "https://up.example/v1", '["sk-a"]', '[{"alias":"gpt-public","upstream":"gpt-real"}]', 1, 1),
    )
    row = db.query_one("SELECT CAST(key AS TEXT) AS key FROM channel")
    assert row is not None
    channel_key = row["key"]
    routing = (
        '{"strategy":"priority","tiers":['
        '{"id":"primary","priority":10,"context_window":0,"selector":"round_robin","routes":[{"channel_key":"'
        + channel_key
        + '","upstream_model":"gpt-real","weight":3}]},'
        '{"id":"fallback","priority":1,"context_window":0,"selector":"p2c","routes":[]}]}'
    )
    db.execute(
        "INSERT INTO api_models (alias, upstream, status, routing, created_at, updated_at) VALUES (?, ?, ?, ?, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
        ("gpt-public", "gpt-real", 1, routing),
    )
    catalog = load_catalog(db)
    assert len(catalog.units) == 1
    unit = catalog.units[0]
    assert unit.public_model == "gpt-public" and unit.upstream_model == "gpt-real"
    assert unit.layer_strategy == "priority" and unit.selector == "round_robin"
    assert unit.priority == 10 and unit.weight == 3
