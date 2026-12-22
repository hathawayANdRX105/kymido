"""公开模型目录（api_models）的持久化、校验与路由配置验证。"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from g0_core.core import CodedError
from g0_core.db import Database
from g0_core.dto import Patch
from g0_core.helper import mask_secret, now_iso, parse_json, parse_json_or

_COLUMNS = (
    "CAST(m.key AS TEXT) AS key, m.alias, m.description, m.upstream, m.owner, m.api_key, m.masked_key, m.model_type, "
    "m.base_url, m.llm_icon, m.capabilities, m.speed, m.rating, m.usage_count, m.max_tokens, "
    "m.is_vision, m.is_tool, m.status, m.input_per_1k, m.output_per_1k, "
    "m.multiplier, m.context_window, m.routing, m.created_at, m.updated_at"
)


class ModelError(CodedError):
    """模型校验/查找失败；`code` 标识原因，`message` 是稳定文本。"""


@dataclass(frozen=True, slots=True)
class ModelView:
    """模型管理面的对外视图（不含明文 api_key）。"""

    key: str
    alias: str
    name: str
    description: str
    upstream: str
    owner: str
    model_type: str
    base_url: str
    llm_icon: str | None
    masked_key: str
    capabilities: Any
    speed: float
    rating: Any
    usage_count: int
    max_tokens: int
    is_vision: bool
    is_tool: bool
    status: int
    input_per_1k: float
    output_per_1k: float
    multiplier: float
    context_window: int | None
    routing: Any
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        """转成 JSON 形状：alias 同时以 name 暴露给前端。"""
        return {
            "key": self.key,
            "alias": self.alias,
            "name": self.name,
            "description": self.description,
            "upstream": self.upstream,
            "owner": self.owner,
            "model_type": self.model_type,
            "base_url": self.base_url,
            "llm_icon": self.llm_icon,
            "masked_key": self.masked_key,
            "capabilities": self.capabilities,
            "speed": self.speed,
            "rating": self.rating,
            "usage_count": self.usage_count,
            "max_tokens": self.max_tokens,
            "is_vision": self.is_vision,
            "is_tool": self.is_tool,
            "status": self.status,
            "input_per_1k": self.input_per_1k,
            "output_per_1k": self.output_per_1k,
            "multiplier": self.multiplier,
            "context_window": self.context_window,
            "routing": self.routing,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True, slots=True)
class ModelPage:
    """模型列表的一页。"""

    items: tuple[ModelView, ...]
    total: int
    page: int
    size: int

    def to_dict(self) -> dict[str, Any]:
        """转成前端分页形状。"""
        return {"items": [item.to_dict() for item in self.items], "total": self.total, "page": self.page, "size": self.size}


def _view(row: Any) -> ModelView:
    masked = row["masked_key"] or mask_secret(row["api_key"] or "")
    routing = parse_json_or(row["routing"], None) if row["routing"] is not None else None
    return ModelView(
        key=str(row["key"]),
        alias=row["alias"],
        name=row["alias"],
        description=row["description"],
        upstream=row["upstream"],
        owner=row["owner"],
        model_type=row["model_type"],
        base_url=row["base_url"],
        llm_icon=row["llm_icon"],
        masked_key=masked,
        capabilities=parse_json_or(row["capabilities"], []),
        speed=float(row["speed"]),
        rating=parse_json_or(row["rating"], {}),
        usage_count=int(row["usage_count"]),
        max_tokens=int(row["max_tokens"]),
        is_vision=bool(row["is_vision"]),
        is_tool=bool(row["is_tool"]),
        status=int(row["status"]),
        input_per_1k=float(row["input_per_1k"]),
        output_per_1k=float(row["output_per_1k"]),
        multiplier=float(row["multiplier"]),
        context_window=None if row["context_window"] is None else int(row["context_window"]),
        routing=routing,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_llm_icon(icon: object) -> None:
    match icon:
        case None:
            return
        case str() as text if 1 <= len(text) <= 64 and not text.endswith("-") and text[0].islower() and all(
            ch.islower() or ch.isdigit() or ch == "-" for ch in text
        ):
            return
        case _:
            raise ModelError("bad_llm_icon", "llm_icon is invalid")


def _validate(alias: object, upstream: object, status: object, speed: object, input_price: object, output_price: object, multiplier: object, max_tokens: object, context_window: object) -> None:
    """校验模型数值/字符串字段；不合法抛 ModelError（message 为固定文本）。"""
    match alias:
        case str() as text if 1 <= len(text) <= 128:
            pass
        case _:
            raise ModelError("bad_alias", "invalid alias")
    match upstream:
        case str() as text if text:
            pass
        case _:
            raise ModelError("upstream_required", "upstream required")
    match status:
        case 0 | 1 if not isinstance(status, bool):
            pass
        case _:
            raise ModelError("bad_status", "status must be 0 or 1")
    match speed:
        case int() | float() if _is_finite(speed) and speed >= 0:
            pass
        case _:
            raise ModelError("bad_speed", "speed must be >= 0")
    match input_price:
        case int() | float() if _is_finite(input_price) and input_price >= 0:
            pass
        case _:
            raise ModelError("bad_input_price", "price must be >= 0")
    match output_price:
        case int() | float() if _is_finite(output_price) and output_price >= 0:
            pass
        case _:
            raise ModelError("bad_output_price", "price must be >= 0")
    match multiplier:
        case int() | float() if _is_finite(multiplier) and multiplier > 0:
            pass
        case _:
            raise ModelError("bad_multiplier", "multiplier must be > 0")
    match max_tokens:
        case int() if not isinstance(max_tokens, bool) and max_tokens >= 0:
            pass
        case _:
            raise ModelError("bad_max_tokens", "max_tokens must be >= 0")
    match context_window:
        case None:
            pass
        case int() if not isinstance(context_window, bool) and context_window >= 0:
            pass
        case _:
            raise ModelError("bad_context_window", "context_window must be >= 0")


def _validate_shape(capabilities: object, rating: object) -> None:
    """capabilities 必须是数组、rating 必须是对象。"""
    match (capabilities, rating):
        case (list(), dict()):
            return
        case (list(), _):
            raise ModelError("bad_rating", "rating must be an object")
        case _:
            raise ModelError("bad_capabilities", "capabilities must be an array")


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


_BAD_ROUTING = ModelError("bad_routing", "invalid alias routing")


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


def _resolve_alias(body: dict[str, Any]) -> str:
    """从创建请求体取别名：name 与 alias 都给时必须一致。"""
    name = body.get("name")
    alias = body.get("alias")
    match (name, alias):
        case (str() as left, str() as right) if left != right:
            raise ModelError("bad_alias", "invalid alias")
        case (str() as left, _):
            return left
        case (_, str() as right):
            return right
        case _:
            raise ModelError("bad_alias", "invalid alias")


class ModelService:
    """模型服务：分页、详情、创建、更新、删除与 routing 校验。"""
    def __init__(self, db: Database) -> None:
        self.db = db

    def list_page(self, public_only: bool, page: int, size: int) -> ModelPage:
        """分页列出模型；public_only 只返回 status=1（公开）的行。"""
        page = max(1, page)
        size = max(1, min(100, size))
        offset = (page - 1) * size
        if public_only:
            total_row = self.db.query_one("SELECT COUNT(*) AS n FROM api_models WHERE status = 1")
            rows = self.db.query(
                f"SELECT {_COLUMNS} FROM api_models m WHERE m.status = 1 ORDER BY m.alias, m.key LIMIT ? OFFSET ?",
                (size, offset),
            )
        else:
            total_row = self.db.query_one("SELECT COUNT(*) AS n FROM api_models")
            rows = self.db.query(
                f"SELECT {_COLUMNS} FROM api_models m ORDER BY m.alias, m.key LIMIT ? OFFSET ?",
                (size, offset),
            )
        total = int(total_row["n"]) if total_row is not None else 0
        return ModelPage(items=tuple(_view(row) for row in rows), total=total, page=page, size=size)

    def get(self, key: str) -> ModelView | None:
        """按 key 读模型详情；不存在返回 None。"""
        row = self.db.query_one(f"SELECT {_COLUMNS} FROM api_models m WHERE m.key = ?", (key,))
        return None if row is None else _view(row)

    def _validate_routing(self, routing: object) -> None:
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
                rows = self.db.query("SELECT models FROM channel WHERE key = ?", (channel_key,))
                if len(rows) != 1 or not _channel_has_upstream_model(rows[0]["models"], upstream_model):
                    raise _BAD_ROUTING
                route_count += 1
        if route_count == 0:
            raise _BAD_ROUTING

    def create(self, body: dict[str, Any]) -> ModelView:
        """创建模型别名：校验 → 落库（隐藏 api_key，存掩码）→ 返回视图。"""
        alias = _resolve_alias(body)
        upstream = body.get("upstream")
        status = body.get("status", 1)
        speed = body.get("speed", 0)
        input_per_1k = body.get("input_per_1k", 0)
        output_per_1k = body.get("output_per_1k", 0)
        multiplier = body.get("multiplier", 1)
        max_tokens = body.get("max_tokens", 0)
        context_window = body.get("context_window")
        _validate(alias, upstream, status, speed, input_per_1k, output_per_1k, multiplier, max_tokens, context_window)

        llm_icon = body.get("llm_icon")
        _validate_llm_icon(llm_icon)
        capabilities = body.get("capabilities", [])
        rating = body.get("rating", {})
        _validate_shape(capabilities, rating)
        routing = body.get("routing")
        match routing:
            case None:
                pass
            case _:
                self._validate_routing(routing)

        api_key = body.get("api_key")
        masked = mask_secret(api_key or "")
        stamp = now_iso()
        params = (
            alias,
            body.get("description", ""),
            upstream,
            body.get("owner", ""),
            llm_icon,
            api_key,
            masked,
            body.get("model_type", ""),
            body.get("base_url", ""),
            json.dumps(capabilities, ensure_ascii=False),
            float(speed),
            json.dumps(rating, ensure_ascii=False),
            int(max_tokens),
            int(bool(body.get("is_vision", False))),
            int(bool(body.get("is_tool", False))),
            int(status),
            float(input_per_1k),
            float(output_per_1k),
            float(multiplier),
            context_window,
            json.dumps(routing, ensure_ascii=False),
            stamp,
            stamp,
        )
        key = self._insert_model(params)
        created = self.get(str(key))
        assert created is not None
        return created

    def _insert_model(self, params: tuple[Any, ...]) -> int:
        """插入模型行，返回自增 key；唯一约束冲突归为 alias_taken。"""
        try:
            return self.db.insert(
                "INSERT INTO api_models (alias, description, upstream, owner, llm_icon, api_key, masked_key, model_type, base_url, "
                "capabilities, speed, rating, max_tokens, is_vision, is_tool, status, input_per_1k, output_per_1k, multiplier, "
                "context_window, routing, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                params,
            )
        except Exception as exc:  # noqa: BLE001 - 唯一约束冲突归为别名占用
            if "UNIQUE" in str(exc).upper():
                raise ModelError("alias_taken", "alias already taken") from exc
            raise

    def update(self, key: str, body: dict[str, Any]) -> ModelView:
        """更新模型别名：省略字段保留原值；显式 null 清空可空字段；返回更新后的视图。"""
        current = self.get(key)
        if current is None:
            raise ModelError("not_found", "model not found")
        alias = self._resolve_update_alias(body, current.alias)
        fields = self._merged_fields(body, current)
        _validate(alias, fields["upstream"], fields["status"], fields["speed"], fields["input_per_1k"], fields["output_per_1k"], fields["multiplier"], fields["max_tokens"], fields["context_window"])
        _validate_llm_icon(fields["llm_icon"])
        match fields["usage_count"]:
            case int() if not isinstance(fields["usage_count"], bool) and fields["usage_count"] >= 0:
                pass
            case _:
                raise ModelError("bad_usage_count", "max_tokens must be >= 0")
        _validate_shape(fields["capabilities"], fields["rating"])
        api_key_change = "api_key" in body
        api_key, masked = self._resolve_api_key(key, current.masked_key, body) if api_key_change else self._current_api_key(key, current.masked_key)
        self._update_model(key, alias, fields, masked, api_key_change, api_key)
        updated = self.get(key)
        assert updated is not None
        return updated

    def _resolve_update_alias(self, body: dict[str, Any], current_alias: str) -> str:
        name_patch = Patch.from_body(body, "name")
        alias_patch = Patch.from_body(body, "alias")
        match (name_patch.value() if name_patch.is_set() else None, alias_patch.value() if alias_patch.is_set() else None):
            case (str() as left, str() as right) if left != right:
                raise ModelError("bad_alias", "invalid alias")
            case (str() as left, _):
                return left
            case (_, str() as right):
                return right
            case _:
                return current_alias

    @staticmethod
    def _merged_fields(body: dict[str, Any], current: ModelView) -> dict[str, Any]:
        """按 Patch 语义合并可写字段：省略保留当前值，显式 null 清空可空字段。"""
        return {
            "description": Patch.from_body(body, "description").resolve(current.description),
            "upstream": Patch.from_body(body, "upstream").resolve(current.upstream),
            "owner": Patch.from_body(body, "owner").resolve(current.owner),
            "model_type": Patch.from_body(body, "model_type").resolve(current.model_type),
            "base_url": Patch.from_body(body, "base_url").resolve(current.base_url),
            "llm_icon": Patch.from_body(body, "llm_icon").resolve_nullable(current.llm_icon),
            "speed": Patch.from_body(body, "speed").resolve(current.speed),
            "usage_count": Patch.from_body(body, "usage_count").resolve(current.usage_count),
            "max_tokens": Patch.from_body(body, "max_tokens").resolve(current.max_tokens),
            "is_vision": Patch.from_body(body, "is_vision").resolve(current.is_vision),
            "is_tool": Patch.from_body(body, "is_tool").resolve(current.is_tool),
            "status": Patch.from_body(body, "status").resolve(current.status),
            "input_per_1k": Patch.from_body(body, "input_per_1k").resolve(current.input_per_1k),
            "output_per_1k": Patch.from_body(body, "output_per_1k").resolve(current.output_per_1k),
            "multiplier": Patch.from_body(body, "multiplier").resolve(current.multiplier),
            "context_window": Patch.from_body(body, "context_window").resolve_nullable(current.context_window),
            "capabilities": Patch.from_body(body, "capabilities").resolve(current.capabilities),
            "rating": Patch.from_body(body, "rating").resolve(current.rating),
            "routing": Patch.from_body(body, "routing").resolve_nullable(current.routing),
        }

    def _current_api_key(self, key: str, masked: str) -> tuple[str | None, str]:
        row = self.db.query_one("SELECT api_key FROM api_models WHERE key = ?", (key,))
        return (None if row is None else row["api_key"]), masked

    def _resolve_api_key(self, _key: str, _masked: str, body: dict[str, Any]) -> tuple[str | None, str]:
        value = body.get("api_key")
        api_key: str | None = value if isinstance(value, str) and value else None
        return api_key, mask_secret(api_key or "")

    def _update_model(self, key: str, alias: str, f: dict[str, Any], masked: str, api_key_change: bool, api_key: str | None) -> None:
        params = (
            alias,
            f["description"],
            f["upstream"],
            f["owner"],
            f["llm_icon"],
            f["model_type"],
            f["base_url"],
            json.dumps(f["capabilities"], ensure_ascii=False),
            float(f["speed"]),
            json.dumps(f["rating"], ensure_ascii=False),
            int(f["usage_count"]),
            int(f["max_tokens"]),
            int(bool(f["is_vision"])),
            int(bool(f["is_tool"])),
            int(f["status"]),
            float(f["input_per_1k"]),
            float(f["output_per_1k"]),
            float(f["multiplier"]),
            f["context_window"],
            json.dumps(f["routing"], ensure_ascii=False),
            masked,
            int(bool(api_key_change)),
            api_key,
            now_iso(),
            key,
        )
        try:
            self.db.execute(
                "UPDATE api_models SET alias = ?, description = ?, upstream = ?, owner = ?, llm_icon = ?, model_type = ?, base_url = ?, "
                "capabilities = ?, speed = ?, rating = ?, usage_count = ?, max_tokens = ?, is_vision = ?, is_tool = ?, status = ?, "
                "input_per_1k = ?, output_per_1k = ?, multiplier = ?, context_window = ?, routing = ?, masked_key = ?, "
                "api_key = CASE WHEN ? THEN ? ELSE api_key END, updated_at = ? WHERE key = ?",
                params,
            )
        except Exception as exc:  # noqa: BLE001
            if "UNIQUE" in str(exc).upper():
                raise ModelError("alias_taken", "alias already taken") from exc
            raise

    def remove(self, key: str) -> bool:
        """按 key 删除模型；返回是否真的删除了一行。"""
        return self.db.execute("DELETE FROM api_models WHERE key = ?", (key,)) > 0
