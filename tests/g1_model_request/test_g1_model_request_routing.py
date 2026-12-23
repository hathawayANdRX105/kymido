"""g1_model_request.routing：四种选择器、分层策略、健康冷却与 fallback。"""

from __future__ import annotations

import random

import pytest

from g0_core.catalog_types import (
    BASELINE_GROUP,
    ChannelKey,
    ChannelRecord,
    ChannelSettings,
    RouteUnitRecord,
)
from g1_model_request.routing import (
    AllUnavailable,
    AttemptOutcome,
    AttemptReport,
    HealthSettings,
    HealthTable,
    LayerStrategy,
    ModelUnknown,
    RoutePolicy,
    RouteRequest,
    RoundRobinTable,
    SelectedRoute,
    SelectorKind,
    pick_by_kind,
    select_route,
)


def channel(
    key: str,
    *,
    priority: int = 0,
    fallback: bool = False,
    keys: tuple[str, ...] = ("sk",),
    window: int = 0,
    status: int = 1,
) -> ChannelRecord:
    """构造一个渠道记录（默认启用、一个密钥）。"""
    return ChannelRecord(
        key=key,
        name=key,
        provider_type="openai",
        base_url=f"https://{key}.example",
        keys=tuple(ChannelKey(index, secret) for index, secret in enumerate(keys)),
        max_concurrency=32,
        status=status,
        settings=ChannelSettings(priority=priority, fallback=fallback, context_window=window),
    )


def unit(
    channel_key: str,
    *,
    alias: str = "m",
    key_index: int = 0,
    weight: int = 1,
    layer: str = "",
    selector: str | None = None,
    priority: int = 0,
    context_window: int = 0,
    status: int = 1,
) -> RouteUnitRecord:
    """构造一个路由单元。"""
    return RouteUnitRecord(
        key=f"{channel_key}/{key_index}/{alias}",
        group=BASELINE_GROUP,
        public_model=alias,
        channel_key=channel_key,
        key_index=key_index,
        upstream_model=f"up-{channel_key}-{key_index}",
        weight=weight,
        status=status,
        layer_strategy=layer,
        selector=selector,
        priority=priority,
        context_window=context_window,
    )


def pick(units, channels, health, kind, alias="m", seed=7):
    """用固定随机种子跑一次选路并返回结果。"""
    return select_route(
        units,
        channels,
        RouteRequest(BASELINE_GROUP, alias),
        health,
        default_selector=kind,
        rng=random.Random(seed),
    )


def select_layer(units, channels, health):
    """用固定种子跑一次选路（层策略测试用）。"""
    return select_route(units, channels, RouteRequest(BASELINE_GROUP, "m"), health, default_selector=SelectorKind.SEQUENTIAL)


# ---- 策略标签 ----


def test_selector_parse_known_and_unknown() -> None:
    """selector 标签只认四种已知值；None/未知返回 None（回落到进程默认）。"""
    assert SelectorKind.parse("p2c") is SelectorKind.P2C
    assert SelectorKind.parse("round_robin") is SelectorKind.ROUND_ROBIN
    assert SelectorKind.parse(None) is None
    assert SelectorKind.parse("bogus") is None


def test_layer_strategy_parse() -> None:
    """层标签：空串是 legacy，未知标签报错。"""
    assert LayerStrategy.parse("") is LayerStrategy.LEGACY
    assert LayerStrategy.parse("priority") is LayerStrategy.PRIORITY
    assert LayerStrategy.parse("context") is LayerStrategy.CONTEXT
    with pytest.raises(ValueError):
        LayerStrategy.parse("unknown")


def test_route_policy_priority_mapping() -> None:
    """三种层规则映射到同一排序空间：priority 越大越先，context 按窗口倒序。"""
    ch = channel("a", priority=5)
    legacy = RoutePolicy(LayerStrategy.LEGACY, None)
    assert legacy.priority(unit("a"), ch) == 5

    priority_layer = RoutePolicy(LayerStrategy.PRIORITY, None)
    assert priority_layer.priority(unit("a", priority=9), ch) == 9

    context_layer = RoutePolicy(LayerStrategy.CONTEXT, None)
    assert context_layer.priority(unit("a", context_window=1000), ch) == -1000
    assert context_layer.priority(unit("a", context_window=0), ch) == -(2**63)
    assert context_layer.context_window(unit("a", context_window=1000)) == 1000


def test_route_policy_rejects_unknown_selector() -> None:
    """单元带未知 selector 标签时解析失败。"""
    with pytest.raises(ValueError):
        RoutePolicy.from_unit(unit("a", selector="bogus"))


# ---- 四种选择器 ----


def test_sequential_always_takes_head() -> None:
    """sequential 每次从合格池头部开始（目录顺序）。"""
    units = [unit("a"), unit("b")]
    channels = [channel("a"), channel("b")]
    health = HealthTable()
    for _ in range(3):
        result = pick(units, channels, health, SelectorKind.SEQUENTIAL)
        assert isinstance(result, SelectedRoute)
        assert result.unit.key == "a/0/m"


def test_round_robin_continues_after_last() -> None:
    """round_robin 记住上次的选择，从它在池中的后继继续轮转。"""
    units = [unit("a"), unit("b"), unit("c")]
    channels = [channel("a"), channel("b"), channel("c")]
    table = RoundRobinTable()
    seen = []
    for _ in range(4):
        result = select_route(
            units, channels, RouteRequest(BASELINE_GROUP, "m"), HealthTable(), default_selector=SelectorKind.ROUND_ROBIN, round_robin=table
        )
        assert isinstance(result, SelectedRoute)
        seen.append(result.unit.channel_key)
    assert seen == ["a", "b", "c", "a"]


def test_weighted_random_follows_weights() -> None:
    """weighted_random 只按静态权重：100:1 的权重在固定种子下大多选重者。"""
    units = [unit("a", weight=100), unit("b", weight=1)]
    channels = [channel("a"), channel("b")]
    rng = random.Random(3)
    picks = [pick_by_kind(SelectorKind.WEIGHTED_RANDOM, units, HealthTable(), "m", RoundRobinTable(), rng).channel_key for _ in range(200)]
    assert picks.count("a") > 190

    zero = [unit("a", weight=0), unit("b", weight=0)]
    assert pick_by_kind(SelectorKind.WEIGHTED_RANDOM, zero, HealthTable(), "m", RoundRobinTable(), random.Random(0)) in zero


def test_p2c_prefers_healthy_and_fast() -> None:
    """p2c 比较先验×似然：健康分低或延迟高的单元被选中的次数明显更少。"""
    units = [unit("good"), unit("bad", weight=1)]
    channels = [channel("good"), channel("bad")]
    health = HealthTable()
    # bad 连续失败进入冷却前的分数下降 + 高延迟。
    for _ in range(10):
        health.record("bad/0/m", AttemptReport(AttemptOutcome.FATAL))
        health.record("good/0/m", AttemptReport(AttemptOutcome.SUCCESS, latency_ms=10))
    rng = random.Random(11)
    picks = [pick_by_kind(SelectorKind.P2C, units, health, "m", RoundRobinTable(), rng).channel_key for _ in range(200)]
    assert picks.count("good") > 150


def test_p2c_single_unit_returns_it() -> None:
    """p2c 只有一个候选时直接返回它。"""
    only = unit("a")
    assert pick_by_kind(SelectorKind.P2C, [only], HealthTable(), "m", RoundRobinTable(), random.Random(0)) is only


# ---- 健康与冷却 ----


def test_health_cooldown_ladder_and_retry_after() -> None:
    """冷却阶梯从 base 起递增到上限；Retry-After 覆盖并钳到上限。"""
    now = [0]
    settings = HealthSettings(cooldown_base_ms=300, cooldown_max_ms=8_000, cooldown_ramp_steps=4)
    health = HealthTable(settings, clock=lambda: now[0])
    health.record("u", AttemptReport(AttemptOutcome.FATAL))
    first = health.remaining_cooldown_ms("u")
    assert first == 300  # 第一次失败从 base 起步
    now[0] += 1_000
    health.record("u", AttemptReport(AttemptOutcome.FATAL))
    second = health.remaining_cooldown_ms("u")
    assert second > first
    for _ in range(10):
        now[0] += 1_000
        health.record("u", AttemptReport(AttemptOutcome.FATAL))
    assert health.remaining_cooldown_ms("u") <= 8_000
    now[0] += 1_000
    health.record("u", AttemptReport(AttemptOutcome.FATAL, retry_after_ms=60_000))
    assert health.remaining_cooldown_ms("u") == 8_000

    throttled = HealthTable(HealthSettings(cooldown_base_ms=300, throttle_max_ms=1_000, cooldown_ramp_steps=1), clock=lambda: now[0])
    throttled.record("t", AttemptReport(AttemptOutcome.THROTTLED))
    assert throttled.remaining_cooldown_ms("t") == 300  # 第一次失败仍是 base
    throttled.record("t", AttemptReport(AttemptOutcome.THROTTLED))
    assert throttled.remaining_cooldown_ms("t") == 1_000  # 429 的上限独立且更低


def test_health_success_clears_cooldown_and_updates_latency() -> None:
    """成功清冷却、把分数拉回 1，并更新延迟 EWMA。"""
    health = HealthTable()
    health.record("u", AttemptReport(AttemptOutcome.FATAL))
    assert health.is_cooling("u")
    health.record("u", AttemptReport(AttemptOutcome.SUCCESS, latency_ms=100))
    assert not health.is_cooling("u")
    entry = health.entry("u")
    assert entry.ewma_score == pytest.approx(0.79) and entry.latency_ewma_ms == pytest.approx(30.0)


def test_health_score_decays_toward_one() -> None:
    """时间衰减让低分向默认值 1 回落。"""
    now = [0]
    health = HealthTable(HealthSettings(score_decay_tau_ms=1_000), clock=lambda: now[0])
    health.record("u", AttemptReport(AttemptOutcome.FATAL))
    low = health.entry("u").ewma_score
    now[0] += 10_000
    assert health.entry("u").ewma_score > low


def test_health_anneal_reduces_streak() -> None:
    """退火：成功后连续失败计数逐步降到 0。"""
    health = HealthTable()
    health.record("u", AttemptReport(AttemptOutcome.FATAL))
    health.record("u", AttemptReport(AttemptOutcome.FATAL))
    health.anneal("u")
    assert health.entry("u").cooldown_streak == 1
    health.anneal("u")
    assert health.entry("u").cooldown_streak == 0


# ---- 选路入口 ----


def test_select_excludes_and_reports_unavailable() -> None:
    """全部冷却时返回最早恢复时间；被排除的单元不参与。"""
    now = [0]
    health = HealthTable(clock=lambda: now[0])
    channels = [channel("a"), channel("b")]
    units = [unit("a"), unit("b")]
    health.record("a/0/m", AttemptReport(AttemptOutcome.FATAL))
    health.record("b/0/m", AttemptReport(AttemptOutcome.FATAL))
    result = select_route(units, channels, RouteRequest(BASELINE_GROUP, "m"), health, now_ms=1)
    assert isinstance(result, AllUnavailable)
    assert result.retry_after_ms > 0

    result = select_route(units, channels, RouteRequest(BASELINE_GROUP, "m", exclude=frozenset({"a/0/m", "b/0/m"})), health)
    assert isinstance(result, ModelUnknown)


def test_select_skips_disabled_and_respects_min_context() -> None:
    """禁用渠道与不足最小上下文窗口的单元都被过滤。"""
    health = HealthTable()
    channels = [channel("a", window=1_000), channel("b", window=100_000, status=0)]
    units = [unit("a"), unit("b")]
    assert select_route(units, channels, RouteRequest(BASELINE_GROUP, "m"), health).unit.channel_key == "a"  # type: ignore[union-attr]
    assert isinstance(select_route(units, channels, RouteRequest(BASELINE_GROUP, "m", min_context=50_000), health), ModelUnknown)


def test_select_prefers_primary_channels_then_fallback() -> None:
    """普通渠道有候选时不用 fallback 渠道；普通渠道全被排除时才用 fallback。"""
    channels = [channel("primary"), channel("backup", fallback=True)]
    units = [unit("primary"), unit("backup")]
    health = HealthTable()
    assert select_route(units, channels, RouteRequest(BASELINE_GROUP, "m"), health).unit.channel_key == "primary"  # type: ignore[union-attr]
    excluded = RouteRequest(BASELINE_GROUP, "m", exclude=frozenset({"primary/0/m"}))
    assert select_route(units, channels, excluded, health).unit.channel_key == "backup"  # type: ignore[union-attr]


def test_layer_priority_keeps_highest_tier_only() -> None:
    """priority 层只保留最高 priority 的单元。"""
    channels = [channel("a"), channel("b")]
    units = [unit("a", layer="priority", priority=1), unit("b", layer="priority", priority=9)]
    result = select_layer(units, channels, HealthTable())
    assert isinstance(result, SelectedRoute)
    assert result.unit.channel_key == "b"


def test_layer_legacy_uses_channel_priority() -> None:
    """legacy 层沿用渠道 settings.priority。"""
    channels = [channel("a", priority=1), channel("b", priority=7)]
    units = [unit("a"), unit("b")]
    result = select_layer(units, channels, HealthTable())
    assert isinstance(result, SelectedRoute)
    assert result.unit.channel_key == "b"


def test_layer_context_prefers_smallest_sufficient_window() -> None:
    """context 层优先最小的充分窗口（节省大窗口单元）；无窗口者优先级最低。"""
    channels = [channel("small"), channel("big"), channel("none")]
    units = [
        unit("small", layer="context", context_window=16_000),
        unit("big", layer="context", context_window=100_000),
        unit("none", layer="context", context_window=0),
    ]
    result = select_layer(units, channels, HealthTable())
    assert isinstance(result, SelectedRoute)
    assert result.unit.channel_key == "small"

    # 请求需要 50k 上下文时小窗口被过滤，大窗口胜出。
    need_big = select_route(
        units, channels, RouteRequest(BASELINE_GROUP, "m", min_context=50_000), HealthTable(), default_selector=SelectorKind.SEQUENTIAL
    )
    assert isinstance(need_big, SelectedRoute)
    assert need_big.unit.channel_key == "big"


def test_tier_selector_overrides_default() -> None:
    """层上的 selector 标签覆盖进程默认选择器。"""
    channels = [channel("a"), channel("b")]
    units = [unit("a", selector="sequential"), unit("b", selector="sequential")]
    result = select_route(
        units, channels, RouteRequest(BASELINE_GROUP, "m"), HealthTable(), default_selector=SelectorKind.WEIGHTED_RANDOM
    )
    assert isinstance(result, SelectedRoute)
    assert result.selector is SelectorKind.SEQUENTIAL
    assert result.unit.channel_key == "a"


def test_selected_route_resolves_key_secret() -> None:
    """选中单元解析出渠道密钥（按 key 下标）与上游模型名。"""
    channels = [channel("a", keys=("sk-0", "sk-1"))]
    units = [unit("a", key_index=1)]
    result = select_route(units, channels, RouteRequest(BASELINE_GROUP, "m"), HealthTable())
    assert isinstance(result, SelectedRoute)
    assert result.key_secret == "sk-1"
    assert result.upstream_model == "up-a-1"
