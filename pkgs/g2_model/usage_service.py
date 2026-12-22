"""用量统计：从本地 `usage_logs` 聚合出前端要的形状。

路由（查询参数为原始字符串键值）：
  * GET /api/log/trend?granularity=hour|day&start=&end=
  * GET /api/log/top?by=user|model&limit=&start=&end=
  * GET /api/log/channel-stats
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from g0_core.core import CodedError
from g0_core.db import Database

DEFAULT_WINDOW_DAYS = 30


@dataclass(frozen=True, slots=True)
class UsageEvent:
    """一次模型调用的用量事件：管理面把它写入 usage_logs（内部计费单位，500_000 = $1）。"""

    user_key: str
    token_key: str
    channel_key: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    cache_creation_tokens: int = 0
    cost: int = 0
    duration_ms: int = 0
    first_token_ms: int = 0
    is_stream: bool = False
    status_code: int = 0


class UsageError(CodedError):
    """用量查询参数错误；`code` 即 wire 码。"""


def record_usage_event(db: Database, event: UsageEvent) -> None:
    """把一次模型调用的用量事件写入 usage_logs（内部计费单位）。"""
    total = event.prompt_tokens + event.completion_tokens
    db.execute(
        "INSERT INTO usage_logs "
        "(user_key, token_key, channel_key, model, prompt, completion, cached_tokens, "
        "cache_creation_tokens, total_tokens, cost, duration_ms, first_token_ms, is_stream, status_code, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))",
        (
            event.user_key,
            event.token_key,
            event.channel_key,
            event.model,
            event.prompt_tokens,
            event.completion_tokens,
            event.cached_tokens,
            event.cache_creation_tokens,
            total,
            float(event.cost),
            event.duration_ms,
            event.first_token_ms,
            1 if event.is_stream else 0,
            event.status_code,
        ),
    )


def _window_clause(start: str | None, end: str | None, params: list[Any]) -> str:
    if start is not None:
        clause = "created_at >= ?"
        params.append(start)
    else:
        clause = f"created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-{DEFAULT_WINDOW_DAYS} days')"
    if end is not None:
        clause += " AND created_at <= ?"
        params.append(end)
    return clause


def _as_int(value: Any) -> int:
    return 0 if value is None else int(value)


def _as_float(value: Any) -> float:
    return 0.0 if value is None else float(value)


class UsageService:
    """用量查询服务：trend / top / channel-stats 聚合。"""
    def __init__(self, db: Database) -> None:
        self.db = db

    def trend(self, granularity: str = "hour", start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        """按 hour/day 分桶的用量趋势，可按 start/end 过滤。"""
        bucket_sql = (
            "strftime('%Y-%m-%d', created_at)"
            if granularity == "day"
            else "strftime('%Y-%m-%dT%H:00:00Z', created_at)"
        )
        params: list[Any] = []
        where = _window_clause(start, end, params)
        rows = self.db.query(
            f"SELECT {bucket_sql} AS bucket, model AS model_name, "
            "SUM(total_tokens) AS tokens, SUM(cost) AS quota, COUNT(*) AS calls, "
            "SUM(duration_ms) AS latency_ms, SUM(first_token_ms) AS first_token_ms, "
            "SUM(CASE WHEN first_token_ms > 0 THEN 1 ELSE 0 END) AS ft_calls, "
            "SUM(prompt) AS prompt_tokens, SUM(completion) AS completion_tokens, "
            "SUM(cached_tokens) AS cached_tokens, SUM(cache_creation_tokens) AS cache_creation_tokens "
            f"FROM usage_logs WHERE {where} GROUP BY bucket, model_name ORDER BY bucket, model_name",
            params,
        )
        return [
            {
                "bucket": row["bucket"],
                "model_name": row["model_name"],
                "tokens": _as_int(row["tokens"]),
                "quota": _as_float(row["quota"]),
                "calls": _as_int(row["calls"]),
                "latency_ms": _as_int(row["latency_ms"]),
                "first_token_ms": _as_int(row["first_token_ms"]),
                "ft_calls": _as_int(row["ft_calls"]),
                "prompt_tokens": _as_int(row["prompt_tokens"]),
                "completion_tokens": _as_int(row["completion_tokens"]),
                "cached_tokens": _as_int(row["cached_tokens"]),
                "cache_creation_tokens": _as_int(row["cache_creation_tokens"]),
            }
            for row in rows
        ]

    def top(self, by: str = "user", limit: int = 50, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        """按 user 或 model 聚合的用量排行（limit 1..50）。"""
        if by not in ("user", "model"):
            raise UsageError("bad_request", "by must be user or model")
        column = "user_key" if by == "user" else "model"
        limit = max(1, min(50, limit))
        params: list[Any] = []
        where = _window_clause(start, end, params)
        params.append(limit)
        rows = self.db.query(
            f"SELECT {column} AS name, SUM(total_tokens) AS tokens, SUM(cost) AS quota, COUNT(*) AS calls "
            f"FROM usage_logs WHERE {where} GROUP BY name ORDER BY tokens DESC LIMIT ?",
            params,
        )
        return [
            {
                "name": row["name"],
                "tokens": _as_int(row["tokens"]),
                "quota": _as_float(row["quota"]),
                "calls": _as_int(row["calls"]),
                "previous_tokens": 0,
            }
            for row in rows
        ]

    def channel_stats(self) -> list[dict[str, Any]]:
        """按渠道聚合的用量统计。"""
        rows = self.db.query(
            "SELECT channel_key, SUM(total_tokens) AS tokens, SUM(prompt) AS prompt_tokens, "
            "SUM(cached_tokens) AS cached_tokens, SUM(cost) AS quota, COUNT(*) AS calls, "
            "SUM(duration_ms) AS latency_ms, SUM(first_token_ms) AS first_token_ms, "
            "SUM(CASE WHEN first_token_ms > 0 THEN 1 ELSE 0 END) AS first_token_calls "
            "FROM usage_logs GROUP BY channel_key ORDER BY tokens DESC"
        )
        return [
            {
                "channel_key": row["channel_key"],
                "tokens": _as_int(row["tokens"]),
                "prompt_tokens": _as_int(row["prompt_tokens"]),
                "cached_tokens": _as_int(row["cached_tokens"]),
                "quota": _as_float(row["quota"]),
                "calls": _as_int(row["calls"]),
                "latency_ms": _as_int(row["latency_ms"]),
                "first_token_ms": _as_int(row["first_token_ms"]),
                "first_token_calls": _as_int(row["first_token_calls"]),
            }
            for row in rows
        ]
