"""别名 routing 配置的校验：层策略、tier 唯一性与路由指向的渠道/上游模型存在性。"""

from __future__ import annotations

from g0_core.db import Database
from g0_core.json_values import parse_json_or

from .errors import ModelError

_BAD_ROUTING = ModelError("bad_routing", "invalid alias routing")


def _channel_has_upstream_model(models_text: str, upstream: str) -> bool:
    """渠道 models 里是否包含给定上游模型（兼容裸字符串与 {alias, upstream} 对象）。"""
    models = parse_json_or(models_text, None)
    match models:
        case list() as items:
            pass
        case _:
            return False
    for item in items:
        match item:
            case str() as candidate:
                pass
            case {"alias": str() as alias, "upstream": str() as mapped}:
                candidate = mapped or alias
            case {"alias": str() as alias}:
                candidate = alias
            case _:
                continue
        if candidate == upstream:
            return True
    return False


def _parse_tier(tier: object) -> tuple[str, int, int, list[object]]:
    """校验一个 routing tier：id 非空、priority/context_window 是非负有界整数、routes 是数组。"""
    match tier:
        case {"id": str() as tier_id, "routes": list() as routes, **rest} if tier_id:
            priority = rest.get("priority", 0)
            context_window = rest.get("context_window", 0)
            match (priority, context_window):
                case (int() as p, int() as w) if not isinstance(p, bool) and not isinstance(w, bool) and 0 <= p <= 2**32 - 1 and 0 <= w <= 10_000_000:
                    return tier_id, p, w, routes
        case _:
            pass
    raise _BAD_ROUTING


def _parse_route(candidate: object) -> tuple[str, str]:
    """校验一条 routing route：渠道 key 与上游模型名都必须非空。"""
    match candidate:
        case {"channel_key": str() as channel_key, "upstream_model": str() as upstream_model} if channel_key and upstream_model:
            return channel_key, upstream_model
        case _:
            raise _BAD_ROUTING


def validate_routing(db: Database, routing: object) -> None:
    """校验别名 routing：strategy 合法、tier 唯一、priority/context 不重复、路由唯一且渠道含上游模型。"""
    match routing:
        case {"strategy": "priority" | "context" as strategy, "tiers": list() as tiers} if tiers:
            pass
        case _:
            raise _BAD_ROUTING
    seen_tier_ids: set[str] = set()
    seen_priorities: set[int] = set()
    seen_windows: set[int] = set()
    seen_route_keys: set[str] = set()
    route_count = 0
    for tier in tiers:
        tier_id, priority, context_window, routes = _parse_tier(tier)
        if tier_id in seen_tier_ids:
            raise _BAD_ROUTING
        if strategy == "priority" and priority in seen_priorities:
            raise _BAD_ROUTING
        if strategy == "context" and context_window in seen_windows:
            raise _BAD_ROUTING
        seen_tier_ids.add(tier_id)
        seen_priorities.add(priority)
        seen_windows.add(context_window)
        for candidate in routes:
            channel_key, upstream_model = _parse_route(candidate)
            identity = f"{len(channel_key)}:{channel_key}{upstream_model}"
            if identity in seen_route_keys:
                raise _BAD_ROUTING
            seen_route_keys.add(identity)
            rows = db.query("SELECT models FROM channel WHERE key = ?", (channel_key,))
            if len(rows) != 1 or not _channel_has_upstream_model(rows[0]["models"], upstream_model):
                raise _BAD_ROUTING
            route_count += 1
    if route_count == 0:
        raise _BAD_ROUTING
