"""渠道探活域：可用性概览、探活历史与手动探活。

`/api/monitor` 系列接口的数据形状对应前端 `ui/api/monitor.ts`。
手动探活会向上游发一次最小 LLM 请求（由 upstream_probe 完成）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from g0_core.core import CodedError
from g0_core.db import Database

from .channel_service import ChannelService
from .upstream_probe import fetch_models, headers_from_settings, probe_channel

DAYS_FALLBACK = 90
DAYS_MAX = 365
HISTORY_SIZE_FALLBACK = 30


def normalize_days(raw: str | None) -> int:
    """解析 days 查询参数：缺省/非法/非正数 → 90，上限 365。"""
    try:
        value = int(raw) if raw is not None else 0
    except ValueError:
        value = 0
    return clamp_days(value)


def clamp_days(days: int) -> int:
    """把天数夹到合法窗口：非正数用默认 90，超过上限按 365。"""
    if days <= 0:
        return DAYS_FALLBACK
    return min(days, DAYS_MAX)


def _num_or_null(value: Any) -> float | None:
    return None if value is None else float(value)


@dataclass(frozen=True, slots=True)
class MonitorProbeResult:
    """一次手动探活的结果（写回历史并返回给调用方）；reply 为模型回复文本。"""
    ok: bool
    status: str
    status_code: int
    latency_ms: int
    model: str
    error_msg: str
    reply: str = ""


class MonitorError(CodedError):
    """探活域错误：not_found / bad_request / upstream_error。"""


def _first_upstream_model(models: Any) -> str | None:
    """渠道 models 里第一个可用的上游模型名（兼容裸字符串与 {alias, upstream} 对象）。"""
    if not isinstance(models, list):
        return None
    return next((name for name in map(_model_name, models) if name), None)


def _model_name(item: object) -> str | None:
    """一条 channel.models 元素对应的上游名；无可用名返回 None。"""
    match item:
        case str() as name if name:
            return name
        case dict():
            for key in ("upstream", "alias"):
                value = item.get(key)
                if isinstance(value, str) and value:
                    return value
        case _:
            pass
    return None


class MonitorService:
    """渠道探活服务：可用性概览、历史、手动探活与模型列表拉取。"""
    def __init__(self, db: Database) -> None:
        self.db = db
        self.channels = ChannelService(db)

    # ---- 可用性 ----
    def availability(self, days: int, page: int, size: int) -> dict[str, Any]:
        """各渠道近 days 天的探活可用性（分页，每渠道一行）。"""
        days_n = clamp_days(days)
        page = max(1, page)
        size = max(1, min(100, size))
        offset = (page - 1) * size
        total_row = self.db.query_one("SELECT COUNT(*) AS n FROM channel")
        total = int(total_row["n"]) if total_row is not None else 0
        rows = self.db.query(
            "SELECT CAST(c.key AS TEXT) AS channel_key, COUNT(m.id) AS total, "
            "COALESCE(SUM(CASE WHEN m.status = 'ok' THEN 1 ELSE 0 END), 0) AS ok_count, "
            "AVG(m.latency_ms) AS avg_latency_ms "
            "FROM channel c LEFT JOIN monitor_history m ON m.channel_key = c.key "
            "AND m.created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now',?) "
            "GROUP BY c.key ORDER BY c.key LIMIT ? OFFSET ?",
            (f"-{days_n} days", size, offset),
        )
        return {
            "items": [self._availability_view(row, days_n) for row in rows],
            "total": total,
            "page": page,
            "size": size,
        }

    @staticmethod
    def _availability_view(row: Any, days: int) -> dict[str, Any]:
        total = int(row["total"])
        ok_count = int(row["ok_count"])
        ratio = (ok_count / total) if total > 0 else None
        return {
            "channel_key": row["channel_key"],
            "days": days,
            "total": total,
            "ok_count": ok_count,
            "availability": ratio,
            "avg_latency_ms": _num_or_null(row["avg_latency_ms"]),
        }

    def channel_availability(self, channel_key: str, days: int) -> dict[str, Any] | None:
        """单渠道近 days 天的可用性；渠道不存在返回 None。"""
        days_n = clamp_days(days)
        row = self.db.query_one(
            "SELECT CAST(c.key AS TEXT) AS channel_key, COUNT(m.id) AS total, "
            "COALESCE(SUM(CASE WHEN m.status = 'ok' THEN 1 ELSE 0 END), 0) AS ok_count, "
            "AVG(m.latency_ms) AS avg_latency_ms "
            "FROM channel c LEFT JOIN monitor_history m ON m.channel_key = c.key "
            "AND m.created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now',?) "
            "WHERE c.key = ? GROUP BY c.key",
            (f"-{days_n} days", channel_key),
        )
        return None if row is None else self._availability_view(row, days_n)

    # ---- 历史 ----
    def history(self, channel_key: str, page: int, size: int) -> dict[str, Any]:
        """单渠道探活历史（created_at 倒序、同时间戳按 id 倒序）。"""
        page = max(1, page)
        size = max(1, min(100, size))
        offset = (page - 1) * size
        total_row = self.db.query_one(
            "SELECT COUNT(*) AS n FROM monitor_history m WHERE m.channel_key = ?", (channel_key,)
        )
        total = int(total_row["n"]) if total_row is not None else 0
        rows = self.db.query(
            "SELECT CAST(m.id AS TEXT) AS id, CAST(m.channel_key AS TEXT) AS channel_key, c.name AS channel_name, m.model, "
            "m.status, m.latency_ms, m.error_msg, m.created_at "
            "FROM monitor_history m JOIN channel c ON c.key = m.channel_key "
            "WHERE m.channel_key = ? ORDER BY m.created_at DESC, m.id DESC LIMIT ? OFFSET ?",
            (channel_key, size, offset),
        )
        items = []
        for row in rows:
            status = row["status"]
            message = row["error_msg"]
            ok = status == "ok"
            items.append(
                {
                    "id": row["id"],
                    "channel_key": row["channel_key"],
                    "channel_name": row["channel_name"],
                    "model": row["model"],
                    "status": status,
                    "error_msg": message,
                    "ok": ok,
                    "latency_ms": int(row["latency_ms"]),
                    "error_kind": "" if ok else status,
                    "message": message,
                    "mode": "chat",
                    "created_at": row["created_at"],
                    "status_code": None,
                    "first_token_ms": None,
                }
            )
        return {"items": items, "total": total, "page": page, "size": size}

    def channel_view(self, channel_key: str, days: int, page: int, size: int) -> dict[str, Any] | None:
        """单渠道组合视图：可用性 + 历史分页。"""
        availability = self.channel_availability(channel_key, days)
        if availability is None:
            return None
        hist = self.history(channel_key, page, size)
        return {
            "history": hist["items"],
            "availability": availability,
            "history_total": hist["total"],
            "history_page": hist["page"],
            "history_size": hist["size"],
        }

    # ---- 记录 ----
    def record(self, channel_key: str, status: str, latency_ms: int, model: str, error_msg: str = "") -> None:
        """记录一次探活结果；写库失败抛 MonitorError(internal)。"""
        try:
            self.db.execute(
                "INSERT INTO monitor_history (channel_key, status, latency_ms, model, error_msg, created_at) "
                "VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))",
                (channel_key, status, latency_ms, model, error_msg),
            )
        except Exception as exc:  # noqa: BLE001
            raise MonitorError("internal", "probe record failed") from exc

    # ---- 手动探活 ----
    def probe(
        self,
        channel_key: str,
        model: str | None = None,
        prompt: str | None = None,
        *,
        timeout: float = 15.0,
    ) -> MonitorProbeResult:
        """手动探活：按 test_model/首个上游模型向上游发最小请求并记录；prompt 缺省为 hi。"""
        channel = self.channels.get(channel_key)
        if channel is None:
            raise MonitorError("not_found", "channel not found")
        chosen = model if model else (channel.test_model or "") if channel.test_model else None
        if not chosen:
            chosen = _first_upstream_model(channel.models)
        if not chosen:
            raise MonitorError("bad_request", "test_model or channel model is required")
        first_key = channel.keys[0] if channel.keys else ""
        custom_headers = headers_from_settings(channel.settings)
        result = probe_channel(channel.channel_type, channel.base_url, first_key, chosen, custom_headers, timeout=timeout, prompt=prompt or "")
        status_text = "ok" if result.ok else "error"
        self.record(channel_key, status_text, result.latency_ms, result.model, result.error_msg)
        return MonitorProbeResult(result.ok, status_text, result.status_code, result.latency_ms, result.model, result.error_msg, result.reply)

    def probe_credentials(
        self,
        channel_type: str,
        base_url: str,
        api_key: str,
        model: str | None = None,
        settings: Any = None,
        prompt: str | None = None,
        *,
        timeout: float = 15.0,
    ) -> MonitorProbeResult:
        """用表单当前凭据探活一次（不写渠道历史，用于尚未保存的渠道）。"""
        if not base_url:
            raise MonitorError("bad_request", "base_url required")
        if not model:
            raise MonitorError("bad_request", "model is required")
        custom_headers = headers_from_settings(settings)
        result = probe_channel(channel_type, base_url, api_key, model, custom_headers, timeout=timeout, prompt=prompt or "")
        return MonitorProbeResult(result.ok, "ok" if result.ok else "error", result.status_code, result.latency_ms, result.model, result.error_msg, result.reply)

    def fetch_models_with(self, channel_type: str, base_url: str, api_key: str, settings: Any, *, timeout: float = 15.0) -> list[str]:
        """用给定凭据拉取上游模型列表；非 2xx 抛 MonitorError(upstream_error)。"""
        result = fetch_models(channel_type, base_url, api_key, headers_from_settings(settings), timeout=timeout)
        if result.http_status is not None:
            raise MonitorError("upstream_error", f"upstream HTTP {result.http_status}")
        return list(result.models)
