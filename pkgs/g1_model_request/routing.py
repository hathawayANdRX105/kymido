"""数据面选路：分层策略 + 四种同层选择器 + 健康与冷却。

输入是目录投影（`g0_core.catalog_types.RouteUnitRecord` / `ChannelRecord`）与
每个路由单元的运行时健康状态；输出是选中的单元或“全部不可用”及其恢复时间。
不涉及计量、配额、限流与缓存。

层次：
1. 硬过滤：渠道启用、请求内已排除、不在冷却期、满足最小上下文窗口；
2. 分层：`legacy`（渠道 priority）/ `priority`（单元 priority）/ `context`
   （上下文窗口倒序取最大），只保留最高层；
3. 同层选择：`p2c` / `weighted_random` / `round_robin` / `sequential`；
4. 全部冷却：返回最早恢复的单元与 `retry_after_ms`；没有候选返回模型未知。
"""

from __future__ import annotations

import math
import random
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

from g0_core.catalog_types import ChannelRecord, RouteUnitRecord

# ---- 策略标签 ----


class SelectorKind(StrEnum):
    """同层候选的选择方式；层上的 selector 标签可覆盖进程默认。"""

    P2C = "p2c"
    WEIGHTED_RANDOM = "weighted_random"
    ROUND_ROBIN = "round_robin"
    SEQUENTIAL = "sequential"

    @classmethod
    def parse(cls, text: str | None) -> SelectorKind | None:
        """解析标签；None 或未知标签返回 None（调用方回落到进程默认）。"""
        if text is None:
            return None
        try:
            return cls(text)
        except ValueError:
            return None


class LayerStrategy(StrEnum):
    """别名层的排序方式；空标签沿用旧目录的渠道级优先级。"""

    LEGACY = "legacy"
    PRIORITY = "priority"
    CONTEXT = "context"

    @classmethod
    def parse(cls, text: str) -> LayerStrategy:
        """解析层标签：空串 → legacy，未知标签抛 ValueError。"""
        if not text:
            return cls.LEGACY
        try:
            return cls(text)
        except ValueError as exc:
            raise ValueError(f"invalid layer strategy: {text}") from exc


# ---- 健康与冷却 ----


@dataclass(frozen=True, slots=True)
class HealthSettings:
    """健康参数默认值：EWMA 系数、冷却阶梯与衰减时间常数。"""

    enabled: bool = True
    alpha: float = 0.3
    min_score: float = 0.05
    min_requests: int = 5
    cooldown_base_ms: int = 300
    cooldown_max_ms: int = 8_000
    cooldown_ramp_steps: int = 12
    throttle_max_ms: int = 1_000
    score_decay_tau_ms: int = 900_000
    latency_alpha: float = 0.3


@dataclass(slots=True)
class UnitHealth:
    """单个路由单元的运行时健康：分数、延迟、冷却截止与连续失败数。"""

    ewma_score: float = 1.0
    latency_ewma_ms: float = 0.0
    requests: int = 0
    cooldown_until_ms: int = 0
    cooldown_streak: int = 0
    updated_at_ms: int = -1

    def is_cooling(self, now_ms: int) -> bool:
        """冷却截止时间还没到。"""
        return self.cooldown_until_ms > now_ms

    def remaining_cooldown_ms(self, now_ms: int) -> int:
        """剩余冷却毫秒数；没在冷却时为 0。"""
        return max(0, self.cooldown_until_ms - now_ms)


class AttemptOutcome(StrEnum):
    """一次上游尝试的结局：成功、硬失败或限流（429）。"""

    SUCCESS = "success"
    FATAL = "fatal"
    THROTTLED = "throttled"


@dataclass(frozen=True, slots=True)
class AttemptReport:
    """上报给健康表的一次尝试结果。"""

    outcome: AttemptOutcome
    latency_ms: int = 0
    retry_after_ms: int | None = None


class HealthTable:
    """内存健康表：EWMA 分数/延迟、失败冷却阶梯与时间衰减。线程安全。"""

    def __init__(self, settings: HealthSettings | None = None, clock: Callable[[], int] | None = None) -> None:
        self.settings = settings or HealthSettings()
        self._clock = clock or (lambda: int(time.monotonic() * 1000))
        self._entries: dict[str, UnitHealth] = {}
        self._lock = threading.Lock()

    def _now(self) -> int:
        return self._clock()

    def entry(self, unit_key: str, now_ms: int | None = None) -> UnitHealth:
        """取（并按时间衰减）单元状态的只读副本；未知单元返回满分默认值。"""
        now = self._now() if now_ms is None else now_ms
        with self._lock:
            health = self._entries.setdefault(unit_key, UnitHealth(updated_at_ms=now))
            self._decay(health, now)
            return replace(health)

    def _decay(self, health: UnitHealth, now_ms: int) -> None:
        """分数向默认值 1 衰减：prior' = 1 - (1-prior)·exp(-Δt/τ)。"""
        tau = self.settings.score_decay_tau_ms
        if tau <= 0 or health.updated_at_ms < 0:
            health.updated_at_ms = now_ms
            return
        elapsed = max(0, now_ms - health.updated_at_ms)
        if elapsed == 0:
            return
        factor = math.exp(-elapsed / tau)
        health.ewma_score = 1.0 - (1.0 - health.ewma_score) * factor
        health.updated_at_ms = now_ms

    def is_cooling(self, unit_key: str, now_ms: int | None = None) -> bool:
        """该单元是否在冷却期。"""
        now = self._now() if now_ms is None else now_ms
        with self._lock:
            health = self._entries.get(unit_key)
            return health is not None and health.is_cooling(now)

    def remaining_cooldown_ms(self, unit_key: str, now_ms: int | None = None) -> int:
        """该单元剩余冷却毫秒数。"""
        now = self._now() if now_ms is None else now_ms
        with self._lock:
            health = self._entries.get(unit_key)
            return 0 if health is None else health.remaining_cooldown_ms(now)

    def _cooldown_duration_ms(self, streak: int, throttled: bool) -> int:
        """冷却阶梯：第一次失败是 base，之后按 ((n-1)/N)^2 爬到上限；429 用更低的独立上限。"""
        cfg = self.settings
        ceiling = cfg.throttle_max_ms if throttled else cfg.cooldown_max_ms
        ceiling = max(ceiling, cfg.cooldown_base_ms)
        steps = max(1, cfg.cooldown_ramp_steps)
        progress = min(max(streak - 1, 0), steps) / steps
        return int(cfg.cooldown_base_ms + (ceiling - cfg.cooldown_base_ms) * progress * progress)

    def record(self, unit_key: str, report: AttemptReport) -> None:
        """记录一次尝试：成功拉高分数并清冷却，失败按阶梯进入冷却。"""
        now = self._now()
        with self._lock:
            health = self._entries.setdefault(unit_key, UnitHealth(updated_at_ms=now))
            self._decay(health, now)
            health.requests += 1
            match report.outcome:
                case AttemptOutcome.SUCCESS:
                    health.ewma_score = self.settings.alpha * 1.0 + (1 - self.settings.alpha) * health.ewma_score
                    if report.latency_ms > 0:
                        alpha = self.settings.latency_alpha
                        health.latency_ewma_ms = alpha * report.latency_ms + (1 - alpha) * health.latency_ewma_ms
                    health.cooldown_until_ms = 0
                    health.cooldown_streak = 0
                case AttemptOutcome.THROTTLED | AttemptOutcome.FATAL:
                    throttled = report.outcome is AttemptOutcome.THROTTLED
                    health.ewma_score = max(self.settings.min_score, (1 - self.settings.alpha) * health.ewma_score)
                    health.cooldown_streak += 1
                    duration = self._cooldown_duration_ms(health.cooldown_streak, throttled)
                    if report.retry_after_ms is not None:
                        duration = min(max(duration, report.retry_after_ms), self.settings.cooldown_max_ms)
                    health.cooldown_until_ms = now + duration
            health.updated_at_ms = now

    def anneal(self, unit_key: str) -> None:
        """成功后逐渐降低冷却阶梯（空闲退火）：连续失败计数减一。"""
        with self._lock:
            health = self._entries.get(unit_key)
            if health is not None and health.cooldown_streak > 0:
                health.cooldown_streak -= 1


# ---- 层策略 ----


def _legacy_priority(unit: RouteUnitRecord, channel: ChannelRecord) -> int:
    return channel.settings.priority


def _tier_priority(unit: RouteUnitRecord, _channel: ChannelRecord) -> int:
    return unit.priority


def _context_priority(unit: RouteUnitRecord, _channel: ChannelRecord) -> int:
    # 最小充分窗口优先（min_context 已滤掉不够的），把大窗口留给大请求。
    return -unit.context_window if unit.context_window else -(2**63)


_LAYER_PRIORITIES: dict[LayerStrategy, Callable[[RouteUnitRecord, ChannelRecord], int]] = {
    LayerStrategy.LEGACY: _legacy_priority,
    LayerStrategy.PRIORITY: _tier_priority,
    LayerStrategy.CONTEXT: _context_priority,
}


@dataclass(frozen=True, slots=True)
class RoutePolicy:
    """一个路由单元解析后的策略：层类型与同层选择器。"""

    strategy: LayerStrategy
    selector: SelectorKind | None

    @classmethod
    def from_unit(cls, unit: RouteUnitRecord) -> RoutePolicy:
        """从单元的层标签与 selector 标签解析策略；未知标签抛 ValueError。"""
        strategy = LayerStrategy.parse(unit.layer_strategy)
        selector = SelectorKind.parse(unit.selector)
        if unit.selector is not None and selector is None:
            raise ValueError(f"invalid selector kind: {unit.selector}")
        return cls(strategy, selector)

    def context_window(self, unit: RouteUnitRecord) -> int:
        """只有 context 层拥有层容量，零值保持无限制语义。"""
        return unit.context_window if self.strategy is LayerStrategy.CONTEXT else 0

    def priority(self, unit: RouteUnitRecord, channel: ChannelRecord) -> int:
        """把三种层规则映射到同一排序空间：数值越大越先选择。"""
        return _LAYER_PRIORITIES[self.strategy](unit, channel)


# ---- 选择结果 ----


@dataclass(frozen=True, slots=True)
class SelectedRoute:
    """选中的路由单元及其解析出的转发目标。"""

    unit: RouteUnitRecord
    channel: ChannelRecord
    upstream_model: str
    key_secret: str
    selector: SelectorKind


@dataclass(frozen=True, slots=True)
class AllUnavailable:
    """有候选但全部不可用（冷却或并发拒绝）；`retry_after_ms` 为最早恢复时间。"""

    retry_after_ms: int


@dataclass(frozen=True, slots=True)
class ModelUnknown:
    """目录里没有该模型的任何候选。"""

    group: str
    model: str


Selection = SelectedRoute | AllUnavailable | ModelUnknown


# ---- 四种同层选择器 ----


@dataclass(slots=True)
class RoundRobinTable:
    """round_robin 的游标：每个别名记住上次选中的单元 key。线程安全。"""

    _last: dict[str, str] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def get(self, alias: str) -> str | None:
        """上次为该别名选中的单元 key。"""
        with self._lock:
            return self._last.get(alias)

    def set(self, alias: str, unit_key: str) -> None:
        """记录本次选择。"""
        with self._lock:
            self._last[alias] = unit_key


@dataclass(frozen=True, slots=True)
class Scored:
    """p2c 的一个候选：静态先验与后验似然。"""

    unit: RouteUnitRecord
    prior: float
    likelihood: float

    @property
    def score(self) -> float:
        """综合得分 = 先验 × 后验似然。"""
        return self.prior * self.likelihood


def _prior(unit: RouteUnitRecord, total_weight: float, count: int) -> float:
    """归一化先验：权重占比；全零权重时平均分配。"""
    if total_weight > 0:
        return unit.weight / total_weight
    return 1.0 / count if count else 0.0


def _likelihood(unit: RouteUnitRecord, health: UnitHealth, best_latency_ms: float, settings: HealthSettings) -> float:
    """后验似然：健康分 × 相对延迟（最快者为 1），夹在 [min_score, 1]。"""
    latency_factor = 1.0
    if best_latency_ms > 0 and health.latency_ewma_ms > 0:
        latency_factor = min(1.0, best_latency_ms / health.latency_ewma_ms)
    return max(settings.min_score, min(1.0, health.ewma_score * latency_factor))


def _weighted_pick(units: Sequence[RouteUnitRecord], rng: random.Random) -> RouteUnitRecord:
    """按权重加权随机；总权重非正时均匀随机。"""
    total = sum(unit.weight for unit in units)
    if total <= 0:
        return units[rng.randrange(len(units))]
    target = rng.uniform(0, total)
    cumulative = 0.0
    for unit in units:
        cumulative += unit.weight
        if target <= cumulative:
            return unit
    return units[-1]


@dataclass(frozen=True, slots=True)
class PickContext:
    """一次同层选择所需的输入。"""

    units: Sequence[RouteUnitRecord]
    health: HealthTable
    alias: str
    round_robin: RoundRobinTable
    rng: random.Random
    now_ms: int


def _pick_sequential(ctx: PickContext) -> RouteUnitRecord:
    return ctx.units[0]


def _pick_weighted_random(ctx: PickContext) -> RouteUnitRecord:
    return _weighted_pick(ctx.units, ctx.rng)


def _pick_round_robin(ctx: PickContext) -> RouteUnitRecord:
    last = ctx.round_robin.get(ctx.alias)
    start = 0
    for index, unit in enumerate(ctx.units):
        if unit.key == last:
            start = index + 1
            break
    picked = ctx.units[start % len(ctx.units)]
    ctx.round_robin.set(ctx.alias, picked.key)
    return picked


def _pick_p2c(ctx: PickContext) -> RouteUnitRecord:
    entries = [ctx.health.entry(unit.key, ctx.now_ms) for unit in ctx.units]
    best_latency = min((entry.latency_ewma_ms for entry in entries if entry.latency_ewma_ms > 0), default=0.0)
    total_weight = float(sum(unit.weight for unit in ctx.units))
    scored = [
        Scored(unit, _prior(unit, total_weight, len(ctx.units)), _likelihood(unit, entry, best_latency, ctx.health.settings))
        for unit, entry in zip(ctx.units, entries, strict=True)
    ]
    if len(scored) == 1:
        return scored[0].unit
    first, second = ctx.rng.sample(scored, 2)
    return first.unit if first.score >= second.score else second.unit


_SELECTORS: dict[SelectorKind, Callable[[PickContext], RouteUnitRecord]] = {
    SelectorKind.P2C: _pick_p2c,
    SelectorKind.WEIGHTED_RANDOM: _pick_weighted_random,
    SelectorKind.ROUND_ROBIN: _pick_round_robin,
    SelectorKind.SEQUENTIAL: _pick_sequential,
}


def pick_by_kind(
    kind: SelectorKind,
    units: Sequence[RouteUnitRecord],
    health: HealthTable,
    alias: str,
    round_robin: RoundRobinTable,
    rng: random.Random,
    now_ms: int | None = None,
) -> RouteUnitRecord:
    """在合格的同层候选里按策略选一个。

    - p2c：抽两个候选，比较 先验×似然（健康分与相对延迟）取高者；
    - weighted_random：只按静态权重；
    - round_robin：从上次的位置之后继续轮转；
    - sequential：每次从合格池头部开始（目录顺序）。
    """
    now = int(time.monotonic() * 1000) if now_ms is None else now_ms
    ctx = PickContext(units=units, health=health, alias=alias, round_robin=round_robin, rng=rng, now_ms=now)
    return _SELECTORS[kind](ctx)


# ---- 选路入口 ----


@dataclass(frozen=True, slots=True)
class RouteRequest:
    """一次选路的输入：模型、要排除的单元与本轮上下文需求。"""

    group: str
    model: str
    exclude: frozenset[str] = frozenset()
    min_context: int | None = None


def _matching(
    units: Iterable[RouteUnitRecord],
    channels: dict[str, ChannelRecord],
    request: RouteRequest,
    health: HealthTable | None,
    now_ms: int,
) -> list[RouteUnitRecord]:
    """目录级过滤：公开模型匹配、渠道启用、未被本请求排除；给了健康表时再排除冷却。"""
    out: list[RouteUnitRecord] = []
    for unit in units:
        if unit.public_model != request.model or unit.status <= 0 or unit.key in request.exclude:
            continue
        channel = channels.get(unit.channel_key)
        if channel is None or channel.status <= 0:
            continue
        if health is not None and health.is_cooling(unit.key, now_ms):
            continue
        out.append(unit)
    return out


def _eligible(
    known: Sequence[RouteUnitRecord],
    channels: dict[str, ChannelRecord],
    request: RouteRequest,
) -> list[RouteUnitRecord]:
    """在已知候选里再按最小上下文窗口过滤。"""
    if request.min_context is None:
        return list(known)
    needed = request.min_context
    out: list[RouteUnitRecord] = []
    for unit in known:
        channel = channels[unit.channel_key]
        if channel.settings.context_window and channel.settings.context_window < needed:
            continue
        if unit.context_window and unit.context_window < needed:
            continue
        out.append(unit)
    return out


def select_route(
    units: Sequence[RouteUnitRecord],
    channels: Sequence[ChannelRecord],
    request: RouteRequest,
    health: HealthTable,
    *,
    default_selector: SelectorKind = SelectorKind.P2C,
    round_robin: RoundRobinTable | None = None,
    rng: random.Random | None = None,
    now_ms: int | None = None,
) -> Selection:
    """按 硬过滤 → 分层 → 同层选择 选出一个路由单元。

    全部冷却时返回最早恢复的 `AllUnavailable(retry_after_ms)`；目录里没有该
    模型时返回 `ModelUnknown`。
    """
    now = int(time.monotonic() * 1000) if now_ms is None else now_ms
    channel_index = {channel.key: channel for channel in channels}

    known = _eligible(_matching(units, channel_index, request, None, now), channel_index, request)
    if not known:
        return ModelUnknown(request.group, request.model)

    # 普通渠道优先；它们全被冷却/排除时才用 fallback 渠道。
    primary = [unit for unit in known if not channel_index[unit.channel_key].settings.fallback]
    fallback = [unit for unit in known if channel_index[unit.channel_key].settings.fallback]
    candidates = [unit for unit in (primary or fallback) if not health.is_cooling(unit.key, now)]
    if not candidates:
        remaining = [health.remaining_cooldown_ms(unit.key, now) for unit in known]
        positive = [value for value in remaining if value > 0]
        return AllUnavailable(min(positive) if positive else 0)

    policies = {unit.key: RoutePolicy.from_unit(unit) for unit in candidates}
    priorities = {unit.key: policies[unit.key].priority(unit, channel_index[unit.channel_key]) for unit in candidates}
    ceiling = max(priorities.values())
    tier = [unit for unit in candidates if priorities[unit.key] == ceiling]

    selector = policies[tier[0].key].selector or default_selector
    chosen = pick_by_kind(selector, tier, health, request.model, round_robin or RoundRobinTable(), rng or random.Random(), now)
    channel = channel_index[chosen.channel_key]
    secret = channel.keys[chosen.key_index].secret if chosen.key_index < len(channel.keys) else ""
    return SelectedRoute(unit=chosen, channel=channel, upstream_model=chosen.upstream_model, key_secret=secret, selector=selector)
