"""通用配置预设的持久化与校验（text / headers / json / options 四种 format）。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from g0_core.core import CodedError
from g0_core.db import Database
from g0_core.helper import now_iso

VALID_FORMATS = ("text", "headers", "json", "options")


class PresetError(CodedError):
    """带错误码的预设失败：name_taken / bad_kind / bad_name / bad_format / bad_body / not_found。"""


@dataclass(frozen=True, slots=True)
class PresetView:
    """预设的对外视图。"""
    key: str
    kind: str
    name: str
    body: str
    format: str
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, str]:
        return {
            "key": self.key,
            "kind": self.kind,
            "name": self.name,
            "body": self.body,
            "format": self.format,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True, slots=True)
class PresetPage:
    """预设列表的一页。"""
    items: tuple[PresetView, ...]
    total: int
    page: int
    size: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "items": [item.to_dict() for item in self.items],
            "total": self.total,
            "page": self.page,
            "size": self.size,
        }


def _view(row: Any) -> PresetView:
    return PresetView(
        key=row["key"],
        kind=row["kind"],
        name=row["name"],
        body=row["body"],
        format=row["format"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _validate_body(format_: str, body: str) -> None:
    if format_ == "text":
        return
    if format_ == "headers":
        try:
            parsed = json.loads(body)
        except ValueError as exc:
            raise PresetError("bad_body", "preset body is invalid for its format") from exc
        if not isinstance(parsed, dict) or not all(isinstance(v, str) for v in parsed.values()):
            raise PresetError("bad_body", "preset body is invalid for its format")
        return
    if format_ in ("json", "options"):
        try:
            json.loads(body)
        except ValueError as exc:
            raise PresetError("bad_body", "preset body is invalid for its format") from exc
        return
    raise PresetError("bad_format", "preset format must be text, headers, json or options")


def _validate(kind: str, name: str, body: str, format_: str) -> None:
    if not (1 <= len(kind) <= 64):
        raise PresetError("bad_kind", "preset kind must be 1-64 chars")
    if not (1 <= len(name) <= 128):
        raise PresetError("bad_name", "preset name must be 1-128 chars")
    if len(body) > 262144:
        raise PresetError("bad_body", "preset body is invalid for its format")
    _validate_body(format_, body)


class PresetService:
    """预设服务：按 kind 过滤分页、创建、更新与删除。"""
    def __init__(self, db: Database) -> None:
        self.db = db

    def list_page(self, kind: str, page: int, size: int) -> PresetPage:
        page = max(1, page)
        size = max(1, min(100, size))
        offset = (page - 1) * size
        if kind:
            total_row = self.db.query_one("SELECT COUNT(*) AS n FROM presets WHERE kind = ?", (kind,))
            rows = self.db.query(
                "SELECT CAST(key AS TEXT) AS key, kind, name, body, format, created_at, updated_at FROM presets "
                "WHERE kind = ? ORDER BY created_at, key LIMIT ? OFFSET ?",
                (kind, size, offset),
            )
        else:
            total_row = self.db.query_one("SELECT COUNT(*) AS n FROM presets")
            rows = self.db.query(
                "SELECT CAST(key AS TEXT) AS key, kind, name, body, format, created_at, updated_at FROM presets "
                "ORDER BY created_at, key LIMIT ? OFFSET ?",
                (size, offset),
            )
        total = int(total_row["n"]) if total_row is not None else 0
        return PresetPage(items=tuple(_view(row) for row in rows), total=total, page=page, size=size)

    def get(self, key: str) -> PresetView | None:
        row = self.db.query_one(
            "SELECT CAST(key AS TEXT) AS key, kind, name, body, format, created_at, updated_at FROM presets WHERE key = ?",
            (key,),
        )
        return None if row is None else _view(row)

    def _name_taken(self, kind: str, name: str, except_key: str = "") -> bool:
        rows = self.db.query("SELECT CAST(key AS TEXT) AS key FROM presets WHERE kind = ? AND name = ?", (kind, name))
        return any(except_key == "" or row["key"] != except_key for row in rows)

    def create(self, kind: str, name: str, body: str, format_: str = "text") -> PresetView:
        _validate(kind, name, body, format_)
        if self._name_taken(kind, name):
            raise PresetError("name_taken", "preset name already taken")
        stamp = now_iso()
        try:
            key = self.db.insert(
                "INSERT INTO presets (kind, name, body, format, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (kind, name, body, format_, stamp, stamp),
            )
        except Exception as exc:  # noqa: BLE001 - 唯一约束冲突归为名称占用
            if "UNIQUE" in str(exc).upper():
                raise PresetError("name_taken", "preset name already taken") from exc
            raise
        view = self.get(str(key))
        if view is None:
            raise PresetError("not_found", "preset not found")
        return view

    def update(self, key: str, name: str | None, body: str | None, format_: str | None) -> PresetView:
        current = self.get(key)
        if current is None:
            raise PresetError("not_found", "preset not found")
        next_name = current.name if name is None else name
        next_body = current.body if body is None else body
        next_format = current.format if format_ is None else format_
        _validate(current.kind, next_name, next_body, next_format)
        if next_name != current.name and self._name_taken(current.kind, next_name, key):
            raise PresetError("name_taken", "preset name already taken")
        self.db.execute(
            "UPDATE presets SET name = ?, body = ?, format = ?, updated_at = ? WHERE key = ?",
            (next_name, next_body, next_format, now_iso(), key),
        )
        updated = self.get(key)
        if updated is None:
            raise PresetError("not_found", "preset not found")
        return updated

    def remove(self, key: str) -> bool:
        return self.db.execute("DELETE FROM presets WHERE key = ?", (key,)) > 0
