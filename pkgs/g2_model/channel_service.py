"""上游渠道的持久化与读取投影。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from g0_core.core import CodedError
from g0_core.db import Database
from g0_core.dto import Patch
from g0_core.helper import now_iso, parse_json, parse_json_or

_COLUMNS = (
    "CAST(key AS TEXT) AS key, name, channel_type, base_url, keys, models, groups, "
    "weight, status, tags, settings, test_model, remark, created_at, updated_at"
)


class ChannelError(CodedError):
    """渠道校验/查找失败；`code` 标识原因，`message` 是回给调用方的稳定文本。"""


@dataclass(frozen=True, slots=True)
class ChannelView:
    """渠道管理面的对外视图（明文 keys 在 keys 字段里）。"""

    key: str
    name: str
    channel_type: str
    base_url: str
    key_count: int
    keys: tuple[str, ...] | None
    models: Any
    groups: tuple[str, ...]
    weight: int
    status: int
    tags: Any
    settings: Any
    test_model: str | None
    remark: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        """转成 JSON 形状：keys 为空时给 null，与前端「未配置密钥」的语义一致。"""
        return {
            "key": self.key,
            "name": self.name,
            "channel_type": self.channel_type,
            "base_url": self.base_url,
            "key_count": self.key_count,
            "keys": None if self.keys is None else list(self.keys),
            "models": self.models,
            "groups": list(self.groups),
            "weight": self.weight,
            "status": self.status,
            "tags": self.tags,
            "settings": self.settings,
            "test_model": self.test_model,
            "remark": self.remark,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True, slots=True)
class ChannelPage:
    """渠道列表的一页。"""

    items: tuple[ChannelView, ...]
    total: int
    page: int
    size: int

    def to_dict(self) -> dict[str, Any]:
        """转成前端分页形状。"""
        return {"items": [item.to_dict() for item in self.items], "total": self.total, "page": self.page, "size": self.size}


def _as_list(value: object) -> list[Any]:
    match value:
        case list() as items:
            return items
        case _:
            return []


def _view(row: Any) -> ChannelView:
    keys = _as_list(parse_json_or(row["keys"], []))
    groups = _as_list(parse_json_or(row["groups"], []))
    return ChannelView(
        key=str(row["key"]),
        name=row["name"],
        channel_type=row["channel_type"],
        base_url=row["base_url"],
        key_count=len(keys),
        keys=tuple(keys) if keys else None,
        models=parse_json_or(row["models"], []),
        groups=tuple(groups),
        weight=int(row["weight"]),
        status=int(row["status"]),
        tags=parse_json_or(row["tags"], {}),
        settings=parse_json_or(row["settings"], {}),
        test_model=row["test_model"],
        remark=row["remark"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _validate_models(models: object) -> None:
    match models:
        case None | list():
            return
        case _:
            raise ChannelError("bad_models", "models must be an array")


def _validate_keys(keys: list[Any]) -> None:
    for key in keys:
        if not isinstance(key, str) or key == "":
            raise ChannelError("empty_key", "keys must not contain empty entries")


def _require_update_text(value: object, code: str, message: str) -> None:
    """更新路径上的必填文本校验：空或类型不符抛 ChannelError。"""
    match value:
        case str() as text if text:
            return
        case _:
            raise ChannelError(code, message)


def _require_text(body: dict[str, Any], field: str, code: str, message: str) -> str:
    value = body.get(field)
    match value:
        case str() as text if text:
            return text
        case _:
            raise ChannelError(code, message)


class ChannelService:
    """渠道服务：分页、详情、创建、更新与删除。"""
    def __init__(self, db: Database) -> None:
        self.db = db

    def list_page(self, page: int, size: int) -> ChannelPage:
        """分页列出渠道，按创建时间与 key 升序。"""
        page = max(1, page)
        size = max(1, min(100, size))
        offset = (page - 1) * size
        total_row = self.db.query_one("SELECT COUNT(*) AS n FROM channel")
        rows = self.db.query(f"SELECT {_COLUMNS} FROM channel ORDER BY created_at, key LIMIT ? OFFSET ?", (size, offset))
        total = int(total_row["n"]) if total_row is not None else 0
        return ChannelPage(items=tuple(_view(row) for row in rows), total=total, page=page, size=size)

    def get(self, key: str) -> ChannelView | None:
        """按 key 读渠道详情；不存在返回 None。"""
        row = self.db.query_one(f"SELECT {_COLUMNS} FROM channel WHERE key = ?", (key,))
        return None if row is None else _view(row)

    def create(self, body: dict[str, Any]) -> ChannelView:
        """创建渠道：校验 name/base_url/keys/models 后落库并返回视图。"""
        name = _require_text(body, "name", "name_required", "name required")
        channel_type = body.get("channel_type") or "openai"
        match channel_type:
            case str() as text if text:
                pass
            case _:
                raise ChannelError("channel_type_required", "channel_type required")
        base_url = _require_text(body, "base_url", "base_url_required", "base_url required")
        keys = _as_list(body.get("keys"))
        if body.get("keys") is not None and not isinstance(body.get("keys"), list):
            raise ChannelError("bad_keys", "keys must be an array")
        _validate_keys(keys)
        models = body["models"] if body.get("models") is not None else []
        _validate_models(models)
        tags = body["tags"] if body.get("tags") is not None else {}
        settings = body["settings"] if body.get("settings") is not None else {}
        stamp = now_iso()
        key = self._insert_channel((name, channel_type, base_url, keys, models, tags, settings, body.get("test_model"), body.get("remark") or "", stamp, stamp))
        created = self.get(str(key))
        assert created is not None
        return created

    def _insert_channel(self, params: tuple[Any, ...]) -> int:
        """插入渠道，返回自增 key。"""
        name, channel_type, base_url, keys, models, tags, settings, test_model, remark, stamp, _ = params
        return self.db.insert(
            "INSERT INTO channel (name, channel_type, base_url, keys, models, groups, weight, status, tags, settings, test_model, remark, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                channel_type,
                base_url,
                json.dumps(keys, ensure_ascii=False),
                json.dumps(models, ensure_ascii=False),
                "[]",
                1,
                1,
                json.dumps(tags, ensure_ascii=False),
                json.dumps(settings, ensure_ascii=False),
                test_model,
                remark,
                stamp,
                stamp,
            ),
        )

    def update(self, key: str, body: dict[str, Any]) -> ChannelView:
        """更新渠道：省略字段保留原值；显式 null 清空可空字段；返回更新后的视图。"""
        current = self.get(key)
        if current is None:
            raise ChannelError("not_found", "channel not found")
        name = Patch.from_body(body, "name").resolve(current.name)
        channel_type = Patch.from_body(body, "channel_type").resolve(current.channel_type)
        base_url = Patch.from_body(body, "base_url").resolve(current.base_url)
        remark = Patch.from_body(body, "remark").resolve(current.remark)
        test_model = Patch.from_body(body, "test_model").resolve_nullable(current.test_model)
        keys = self._patch_list(body, "keys", list(current.keys) if current.keys else [])
        models = Patch.from_body(body, "models").resolve(current.models)
        tags = Patch.from_body(body, "tags").resolve(current.tags)
        settings = Patch.from_body(body, "settings").resolve(current.settings)
        _require_update_text(name, "name_required", "name required")
        _require_update_text(channel_type, "channel_type_required", "channel_type required")
        _require_update_text(base_url, "base_url_required", "base_url required")
        _validate_keys(keys)
        _validate_models(models)
        self.db.execute(
            "UPDATE channel SET name = ?, channel_type = ?, base_url = ?, keys = ?, models = ?, groups = ?, weight = ?, "
            "status = ?, tags = ?, settings = ?, test_model = ?, remark = ?, updated_at = ? WHERE key = ?",
            (
                name,
                channel_type,
                base_url,
                json.dumps(keys, ensure_ascii=False),
                json.dumps(models, ensure_ascii=False),
                json.dumps(list(current.groups), ensure_ascii=False),
                current.weight,
                current.status,
                json.dumps(tags, ensure_ascii=False),
                json.dumps(settings, ensure_ascii=False),
                test_model,
                remark,
                now_iso(),
                key,
            ),
        )
        updated = self.get(key)
        assert updated is not None
        return updated

    def remove(self, key: str) -> bool:
        """按 key 删除渠道；返回是否真的删除了一行。"""
        return self.db.execute("DELETE FROM channel WHERE key = ?", (key,)) > 0

    @staticmethod
    def _patch_list(body: dict[str, Any], field: str, current: list[Any]) -> list[Any]:
        patch = Patch.from_body(body, field)
        match patch.state:
            case "missing":
                return current
            case "clear":
                return []
            case _:
                value = patch.value()
                match value:
                    case list() as items:
                        return items
                    case _:
                        raise ChannelError("bad_keys", "keys must be an array")
