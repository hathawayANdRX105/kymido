"""管理面目录导出：唯一的「数据库 → 数据面目录」投影。

只读取启用的渠道、模型价格与路由单元，产出 `Catalog` 供数据面使用。
路由单元已按 `(渠道, key 下标, 公开模型)` 展开，带 `routing` 的别名按 tiers
覆盖渠道默认展开并投影分层策略（layerStrategy / selector / priority /
contextWindow）。价格从数据库的 `$/M` 换算成内部单位/M（× 500_000）。
"""

from __future__ import annotations

import json
from typing import Any

from g0_core.catalog_types import (
    BASELINE_GROUP,
    FALLBACK_MAX_CONCURRENCY,
    INTERNAL_UNITS_PER_DOLLAR,
    Catalog,
    ChannelKey,
    ChannelRecord,
    ChannelSettings,
    ParsedModel,
    PriceWire,
    RouteUnitRecord,
)
from g0_core.db import Database
from g0_core.json_values import as_dict, as_list, parse_json_or

ENABLED_STATUS = 1


def parse_models(text: str) -> list[ParsedModel]:
    """`channel.models` 接受裸别名或 `{alias, upstream}` 对象；畸形载荷返回空列表。"""
    out: list[ParsedModel] = []
    for item in as_list(parse_json_or(text, None)):
        match item:
            case str() as alias:
                out.append(ParsedModel(alias, alias))
            case {"alias": str() as alias, "upstream": str() as upstream}:
                out.append(ParsedModel(alias, upstream or alias))
            case {"alias": str() as alias}:
                out.append(ParsedModel(alias, alias))
            case _:
                continue
    return out


def parse_channel_keys(text: str) -> tuple[ChannelKey, ...]:
    """解析 `channel.keys` JSON 数组；数组位置即 key 下标。"""
    items = as_list(parse_json_or(text, []))
    return tuple(ChannelKey(index=index, secret=value if isinstance(value, str) else "") for index, value in enumerate(items))


def _as_int(value: object, fallback: int) -> int:
    """JSON 整数取值：非整数（含 bool）用 fallback。"""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return fallback


def parse_settings(text: str) -> ChannelSettings:
    """把不透明的 channel.settings 提升为类型化记录；畸形 blob 使用默认值。"""
    extra = as_dict(parse_json_or(text, None))
    headers = {str(k): v for k, v in as_dict(extra.get("headers")).items() if isinstance(v, str)}
    return ChannelSettings(
        priority=_as_int(extra.get("priority"), 0),
        context_window=_as_int(extra.get("context_window"), 0),
        fallback=bool(extra.get("fallback", False)),
        tpm_limit=_as_int(extra.get("tpm_limit"), 0),
        max_concurrency=max(0, _as_int(extra.get("max_concurrency"), FALLBACK_MAX_CONCURRENCY)),
        headers=headers,
    )


def _load_prices(db: Database) -> list[PriceWire]:
    rows = db.query("SELECT model, input, output, cache FROM model_prices")
    return [
        PriceWire(
            model=row["model"],
            group=BASELINE_GROUP,
            input_per_m=float(row["input"]) * INTERNAL_UNITS_PER_DOLLAR,
            output_per_m=float(row["output"]) * INTERNAL_UNITS_PER_DOLLAR,
            cache_per_m=float(row["cache"]) * INTERNAL_UNITS_PER_DOLLAR,
        )
        for row in rows
    ]


def _load_channel_row(row: Any) -> tuple[ChannelRecord, list[RouteUnitRecord], set[str]]:
    """把一个 channel 行投影成记录、它展开的路由单元以及可路由的上游模型集合。"""
    key = str(row["key"])
    models = parse_models(row["models"])
    weight = max(0, int(row["weight"]))
    settings = parse_settings(row["settings"])
    record = ChannelRecord(
        key=key,
        name=row["name"],
        provider_type=row["channel_type"],
        base_url=row["base_url"],
        keys=parse_channel_keys(row["keys"]),
        max_concurrency=settings.max_concurrency,
        status=int(row["status"]),
        settings=settings,
    )
    units = [
        RouteUnitRecord(
            key=f"{key}/{key_index}/{model.alias}",
            group=BASELINE_GROUP,
            public_model=model.alias,
            channel_key=key,
            key_index=key_index,
            upstream_model=model.upstream,
            weight=weight,
            status=ENABLED_STATUS,
        )
        for key_index, _ in enumerate(record.keys)
        for model in models
    ]
    return record, units, {model.upstream for model in models}


def _load_channels(db: Database) -> tuple[list[ChannelRecord], list[RouteUnitRecord], dict[str, set[str]]]:
    rows = db.query(
        "SELECT CAST(key AS TEXT) AS key, name, channel_type, base_url, keys, models, weight, status, settings "
        "FROM channel WHERE status = 1 ORDER BY created_at, key"
    )
    channels: list[ChannelRecord] = []
    units: list[RouteUnitRecord] = []
    sources: dict[str, set[str]] = {}
    for row in rows:
        record, channel_units, upstream_models = _load_channel_row(row)
        channels.append(record)
        units.extend(channel_units)
        sources[record.key] = upstream_models
    return channels, units, sources


def _routing_tiers(routing: Any) -> list[dict[str, Any]]:
    """校验并取出 routing 的 tiers 列表；畸形 routing 抛 ValueError。"""
    routing_obj = as_dict(routing) if routing is not None else {}
    strategy = routing_obj.get("strategy")
    tiers = routing_obj.get("tiers")
    if strategy not in ("priority", "context") or not as_list(tiers):
        raise ValueError("invalid alias routing")
    return [tier for tier in as_list(tiers) if isinstance(tier, dict)]


def _alias_units_for_plan(
    plan: dict[str, Any],
    channel_index: dict[str, ChannelRecord],
    sources: dict[str, set[str]],
) -> list[RouteUnitRecord]:
    """把一个带 routing 的别名展开成路由单元（替换它原有的渠道默认展开）。"""
    if plan["status"] != ENABLED_STATUS:
        return []
    routing = plan["routing"]
    strategy = as_dict(routing).get("strategy")
    tiers = _routing_tiers(routing)
    tier_routes = [(tier, route) for tier in tiers for route in as_list(tier.get("routes"))]
    return [
        unit
        for tier, route in tier_routes
        for unit in _units_for_route(
            plan,
            channel_index,
            sources,
            tier_selector=tier.get("selector", "p2c"),
            strategy=str(strategy),
            priority=_as_int(tier.get("priority"), 0),
            context_window=_as_int(tier.get("context_window"), 0),
            route=route,
        )
    ]


def _units_for_route(
    plan: dict[str, Any],
    channel_index: dict[str, ChannelRecord],
    sources: dict[str, set[str]],
    *,
    tier_selector: object,
    strategy: str,
    priority: int,
    context_window: int,
    route: object,
) -> list[RouteUnitRecord]:
    """一条 routing route 展开成每个 channel key 一个单元；渠道或上游模型不存在时为空。"""
    route_obj = as_dict(route)
    channel_key = route_obj.get("channel_key")
    upstream_model = route_obj.get("upstream_model")
    if not (isinstance(channel_key, str) and isinstance(upstream_model, str)):
        return []
    channel = channel_index.get(channel_key)
    if channel is None or upstream_model not in sources.get(channel_key, set()):
        return []
    weight = _as_int(route_obj.get("weight"), 1)
    return [
        RouteUnitRecord(
            key=f"{plan['key']}/{channel_key}/{key.index}/{upstream_model}",
            group=BASELINE_GROUP,
            public_model=plan["alias"],
            channel_key=channel_key,
            key_index=key.index,
            upstream_model=upstream_model,
            weight=weight,
            status=ENABLED_STATUS,
            layer_strategy=strategy,
            selector=tier_selector if isinstance(tier_selector, str) else None,
            priority=priority,
            context_window=context_window,
        )
        for key in channel.keys
    ]


def _apply_alias_routing(
    db: Database,
    channels: list[ChannelRecord],
    units: list[RouteUnitRecord],
    sources: dict[str, set[str]],
) -> list[RouteUnitRecord]:
    rows = db.query("SELECT CAST(key AS TEXT) AS key, alias, status, routing FROM api_models WHERE routing <> 'null' ORDER BY alias")
    plans: list[dict[str, Any]] = []
    for row in rows:
        routing = parse_json_or(row["routing"], None)
        if routing is None:
            continue
        plans.append({"key": str(row["key"]), "alias": row["alias"], "status": int(row["status"]), "routing": routing})
    if not plans:
        return units

    replaced = {plan["alias"] for plan in plans}
    channel_index = {channel.key: channel for channel in channels}
    kept = [unit for unit in units if unit.public_model not in replaced]
    for plan in plans:
        kept.extend(_alias_units_for_plan(plan, channel_index, sources))
    return kept


def load_catalog(db: Database) -> Catalog:
    """读取全部目录行，返回完整的线上目录（渠道、路由单元与价格）。"""
    channels, units, sources = _load_channels(db)
    units = _apply_alias_routing(db, channels, units, sources)
    return Catalog(channels=tuple(channels), units=tuple(units), prices=tuple(_load_prices(db)))
