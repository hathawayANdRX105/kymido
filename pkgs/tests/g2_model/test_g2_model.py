"""g2_model / g2_presets：渠道、模型与通用预设的 CRUD、校验与路由验证。"""

from __future__ import annotations

from pathlib import Path

import pytest

from g0_core.db import Database
import g3_migration
from g2_model import ChannelError, ChannelService, ModelError, ModelService
from g2_presets import PresetError, PresetService


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database.open(str(tmp_path / "models.db"))
    g3_migration.apply(database)
    try:
        yield database
    finally:
        database.close()


@pytest.fixture
def channels(db: Database) -> ChannelService:
    return ChannelService(db)


@pytest.fixture
def models(db: Database) -> ModelService:
    return ModelService(db)


# ---- channel ----


def test_channel_full_roundtrip(channels: ChannelService) -> None:
    """渠道全字段往返；更新省略字段保留原值，显式 null 清空。"""
    created = channels.create(
        {
            "name": "完整渠道",
            "channel_type": "anthropic",
            "base_url": "https://provider.example/v1",
            "keys": ["sk-very-secret-provider-key"],
            "models": [{"alias": "gpt-public", "upstream": "gpt-real"}],
            "test_model": "claude-real",
            "remark": "kept",
            "tags": ["prod"],
            "settings": {"timeout": 30, "headers": {"X-Test": "yes"}},
        }
    )
    assert created.key_count == 1
    assert created.keys == ("sk-very-secret-provider-key",)
    assert created.channel_type == "anthropic" and created.test_model == "claude-real"

    fetched = channels.get(created.key)
    assert fetched is not None
    assert fetched.models[0]["alias"] == "gpt-public"
    assert fetched.settings["timeout"] == 30 and fetched.remark == "kept"

    updated = channels.update(
        created.key,
        {
            "name": "renamed",
            "keys": ["second-secret-key"],
            "test_model": None,
            "settings": {"timeout": 60},
        },
    )
    assert updated.name == "renamed"
    assert updated.channel_type == "anthropic" and updated.base_url == "https://provider.example/v1"
    assert updated.test_model is None
    assert updated.models[0]["upstream"] == "gpt-real"
    assert updated.settings == {"timeout": 60}
    assert updated.key_count == 1 and updated.keys == ("second-secret-key",)

    page = channels.list_page(1, 20)
    assert page.total == 1 and page.items[0].name == "renamed"


def test_channel_defaults_and_remove(channels: ChannelService) -> None:
    """渠道默认值（status=1、key_count=0）；按 key 删除返回是否存在。"""
    v = channels.create({"name": "main", "base_url": "https://api.example.com"})
    assert v.key_count == 0 and v.keys is None and v.status == 1
    updated = channels.update(v.key, {"name": "main-2"})
    assert updated.name == "main-2"
    with pytest.raises(ChannelError) as exc:
        channels.update("missing", {})
    assert exc.value.code == "not_found"
    assert channels.remove(v.key)
    assert not channels.remove(v.key)


def test_channel_validation_errors(channels: ChannelService) -> None:
    """缺 name/base_url、空 key、非数组 models 各自返回对应错误码。"""
    for body, code in (
        ({"base_url": "https://x"}, "name_required"),
        ({"name": "n"}, "base_url_required"),
        ({"name": "n", "base_url": "https://x", "keys": ["ok", ""]}, "empty_key"),
        ({"name": "n", "base_url": "https://x", "models": "nope"}, "bad_models"),
    ):
        with pytest.raises(ChannelError) as exc:
            channels.create(body)
        assert exc.value.code == code, body


def test_channel_list_pagination_no_overlap(channels: ChannelService) -> None:
    """分页读取 5 个渠道三页不重叠、总数正确。"""
    for i in range(5):
        channels.create({"name": f"ch-{i}", "base_url": "https://api.example.com"})
    pages = [channels.list_page(p, 2) for p in (1, 2, 3)]
    assert pages[0].total == 5 and len(pages[2].items) == 1
    seen = [item.key for page in pages for item in page.items]
    assert len(seen) == 5 and len(set(seen)) == 5


# ---- model ----


def test_model_full_roundtrip_and_masking(models: ModelService) -> None:
    """模型全字段往返；api_key 不落响应（掩码），更新可改图标/别名/清空可空字段。"""
    created = models.create(
        {
            "name": "gpt-public",
            "upstream": "gpt-real",
            "owner": "admin",
            "api_key": "provider-model-secret",
            "llm_icon": "openai",
            "model_type": "chat",
            "base_url": "https://provider.example/v1",
            "capabilities": ["vision", "tools"],
            "speed": 4.5,
            "rating": {"quality": 5},
            "max_tokens": 128000,
            "is_vision": True,
            "is_tool": True,
            "input_per_1k": 1.25,
            "output_per_1k": 2.5,
            "multiplier": 2,
            "context_window": 200000,
        }
    )
    assert created.name == "gpt-public" and created.llm_icon == "openai"
    assert created.owner == "admin" and created.is_vision and created.is_tool
    assert created.context_window == 200000
    assert "provider-model-secret" not in created.masked_key
    serialized = str(created.to_dict())
    assert "provider-model-secret" not in serialized and "api_key" not in serialized

    retained = models.update(created.key, {"owner": "OpenAI"})
    assert retained.llm_icon == "openai"

    replaced = models.update(created.key, {"llm_icon": "deepseek"})
    assert replaced.llm_icon == "deepseek"
    with pytest.raises(ModelError) as exc:
        models.update(created.key, {"llm_icon": "Bad Icon"})
    assert exc.value.code == "bad_llm_icon"
    assert models.get(created.key).llm_icon == "deepseek"  # type: ignore[union-attr]

    updated = models.update(
        created.key,
        {
            "alias": "gpt-renamed",
            "multiplier": 4,
            "api_key": None,
            "llm_icon": None,
            "context_window": None,
            "status": 0,
        },
    )
    assert updated.alias == "gpt-renamed" and updated.context_window is None
    assert updated.masked_key == "" and updated.llm_icon is None and updated.status == 0


def test_model_validation_errors(models: ModelService) -> None:
    """别名、上游、状态、价格、乘数、max_tokens、context_window、capabilities 等逐项校验。"""
    with pytest.raises(ModelError) as exc:
        models.create({"name": "invalid-icon", "upstream": "gpt-real", "llm_icon": "Bad Icon"})
    assert exc.value.code == "bad_llm_icon"
    for body, code in (
        ({"upstream": "u"}, "bad_alias"),
        ({"name": "a", "upstream": ""}, "upstream_required"),
        ({"name": "a", "upstream": "u", "status": 2}, "bad_status"),
        ({"name": "a", "upstream": "u", "speed": -1}, "bad_speed"),
        ({"name": "a", "upstream": "u", "input_per_1k": -1}, "bad_input_price"),
        ({"name": "a", "upstream": "u", "multiplier": 0}, "bad_multiplier"),
        ({"name": "a", "upstream": "u", "max_tokens": -1}, "bad_max_tokens"),
        ({"name": "a", "upstream": "u", "context_window": -1}, "bad_context_window"),
        ({"name": "a", "upstream": "u", "capabilities": {}}, "bad_capabilities"),
        ({"name": "a", "upstream": "u", "rating": []}, "bad_rating"),
        ({"name": "a", "alias": "b", "upstream": "u"}, "bad_alias"),
    ):
        with pytest.raises(ModelError) as exc:
            models.create(body)
        assert exc.value.code == code, body


def test_model_alias_taken_and_remove(models: ModelService) -> None:
    """别名唯一冲突返回 alias_taken；删除与不存在更新行为。"""
    first = models.create({"name": "dup", "upstream": "u"})
    with pytest.raises(ModelError) as exc:
        models.create({"name": "dup", "upstream": "u2"})
    assert exc.value.code == "alias_taken"
    assert models.list_page(False, 1, 20).total == 1
    assert models.remove(first.key) and not models.remove(first.key)
    with pytest.raises(ModelError) as exc:
        models.update("missing", {})
    assert exc.value.code == "not_found"


def test_model_routing_validation(models: ModelService, channels: ChannelService) -> None:
    """别名 routing 的 tier 唯一性、priority/context 去重、route 唯一与渠道上游存在性校验。"""
    channel = channels.create(
        {"name": "ch", "base_url": "https://api.example.com", "models": [{"alias": "pub", "upstream": "real"}]}
    )
    valid = {
        "strategy": "priority",
        "tiers": [
            {"id": "tier-1", "priority": 10, "routes": [{"channel_key": channel.key, "upstream_model": "real", "weight": 1}]}
        ],
    }
    created = models.create({"name": "routed", "upstream": "real", "routing": valid})
    assert created.routing == valid

    bad_cases = [
        {"strategy": "priority", "tiers": []},
        {"strategy": "unknown", "tiers": valid["tiers"]},
        {
            "strategy": "priority",
            "tiers": [
                {"id": "a", "priority": 1, "routes": [{"channel_key": channel.key, "upstream_model": "real"}]},
                {"id": "a", "priority": 2, "routes": [{"channel_key": channel.key, "upstream_model": "real"}]},
            ],
        },
        {
            "strategy": "priority",
            "tiers": [
                {"id": "a", "priority": 1, "routes": [{"channel_key": channel.key, "upstream_model": "real"}]},
                {"id": "b", "priority": 1, "routes": [{"channel_key": channel.key, "upstream_model": "pub"}]},
            ],
        },
        {
            "strategy": "context",
            "tiers": [
                {"id": "a", "priority": 1, "context_window": 1000, "routes": [{"channel_key": channel.key, "upstream_model": "real"}]},
                {"id": "b", "priority": 2, "context_window": 1000, "routes": [{"channel_key": channel.key, "upstream_model": "real"}]},
            ],
        },
        {"strategy": "priority", "tiers": [{"id": "a", "priority": 1, "routes": [{"channel_key": channel.key, "upstream_model": "nope"}]}]},
        {"strategy": "priority", "tiers": [{"id": "a", "priority": 1, "routes": [{"channel_key": "missing", "upstream_model": "real"}]}]},
        {
            "strategy": "priority",
            "tiers": [
                {
                    "id": "a",
                    "priority": 1,
                    "routes": [
                        {"channel_key": channel.key, "upstream_model": "real"},
                        {"channel_key": channel.key, "upstream_model": "real"},
                    ],
                }
            ],
        },
    ]
    for routing in bad_cases:
        with pytest.raises(ModelError) as exc:
            models.create({"name": "bad-routing", "upstream": "real", "routing": routing})
        assert exc.value.code == "bad_routing", routing


# ---- presets ----


def test_preset_crud_and_kind_filter(db: Database) -> None:
    """预设按 kind 过滤分页、更新保留未变字段、同 kind 重名冲突。"""
    svc = PresetService(db)
    first = svc.create("aliases.description", "别名描述", "你好", "text")
    assert first.body == "你好" and first.kind == "aliases.description"
    svc.create("channels.headers", "请求头", '{"X-Test":"1"}', "headers")

    page = svc.list_page("aliases.description", 1, 20)
    assert page.total == 1 and page.items[0].name == "别名描述"

    updated = svc.update(first.key, "改名", None, None)
    assert updated.name == "改名" and updated.body == "你好"
    assert svc.remove(first.key) and not svc.remove(first.key)

    with pytest.raises(PresetError) as exc:
        svc.create("channels.headers", "请求头", "{}", "headers")
    assert exc.value.code == "name_taken"


def test_preset_validation(db: Database) -> None:
    """四种 format 的 kind/name/body 校验规则（headers 值必须字符串，json/options 必须合法 JSON）。"""
    svc = PresetService(db)
    cases = [
        ({"kind": "", "name": "n", "body": "", "format": "text"}, "bad_kind"),
        ({"kind": "k", "name": "", "body": "", "format": "text"}, "bad_name"),
        ({"kind": "k", "name": "n", "body": "{}", "format": "yaml"}, "bad_format"),
        ({"kind": "k", "name": "n", "body": "[]", "format": "headers"}, "bad_body"),
        ({"kind": "k", "name": "n", "body": '{"X": 1}', "format": "headers"}, "bad_body"),
        ({"kind": "k", "name": "n", "body": "{bad", "format": "json"}, "bad_body"),
        ({"kind": "k", "name": "n", "body": "x" * 262145, "format": "text"}, "bad_body"),
    ]
    for body, code in cases:
        with pytest.raises(PresetError) as exc:
            svc.create(body["kind"], body["name"], body["body"], body["format"])
        assert exc.value.code == code, body
    ok = svc.create("k", "n", "[1,2]", "options")
    assert ok.format == "options"
