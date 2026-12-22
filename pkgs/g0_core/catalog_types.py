"""目录词汇：渠道记录、路由单元与价格行。

纯数据结构，不碰数据库与 HTTP；管理面（g2_model.catalog）负责从库里投影，
数据面（g1_model_request.routing）只读它们做选路。
"""

from __future__ import annotations

from dataclasses import dataclass, field

BASELINE_GROUP = "default"
FALLBACK_MAX_CONCURRENCY = 32
INTERNAL_UNITS_PER_DOLLAR = 500_000.0


@dataclass(frozen=True, slots=True)
class ChannelKey:
    """渠道的一个上游密钥；index 即它在 keys 数组中的下标。"""

    index: int
    secret: str


@dataclass(frozen=True, slots=True)
class ChannelSettings:
    """渠道不透明 settings 提升后的类型化视图。"""

    priority: int = 0
    context_window: int = 0
    fallback: bool = False
    tpm_limit: int = 0
    max_concurrency: int = FALLBACK_MAX_CONCURRENCY
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ChannelRecord:
    """一个启用渠道在目录里的记录。"""

    key: str
    name: str
    provider_type: str
    base_url: str
    keys: tuple[ChannelKey, ...]
    max_concurrency: int
    status: int
    settings: ChannelSettings


@dataclass(frozen=True, slots=True)
class RouteUnitRecord:
    """最小选路对象：(渠道, key 下标, 公开模型, 上游模型) 加层策略与权重。"""

    key: str
    group: str
    public_model: str
    channel_key: str
    key_index: int
    upstream_model: str
    weight: int
    status: int
    layer_strategy: str = ""
    selector: str | None = None
    priority: int = 0
    context_window: int = 0


@dataclass(frozen=True, slots=True)
class PriceWire:
    """一行计价：已经是内部单位/M。"""

    model: str
    group: str
    input_per_m: float
    output_per_m: float
    cache_per_m: float


@dataclass(frozen=True, slots=True)
class ParsedModel:
    """`channel.models` 的一条：公开别名与对应上游模型名。"""

    alias: str
    upstream: str


@dataclass(slots=True)
class Catalog:
    """一次目录投影：渠道、路由单元与价格。"""

    channels: tuple[ChannelRecord, ...] = ()
    units: tuple[RouteUnitRecord, ...] = ()
    prices: tuple[PriceWire, ...] = ()
