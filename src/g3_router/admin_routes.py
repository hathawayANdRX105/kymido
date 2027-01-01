"""模型管理面 HTTP 路由：/api/channel、/api/models、/api/monitor、/api/log 与 /api/presets。

handler 直接收 aiohttp 的 `web.Request`，把服务层（g2_model / g2_presets）的
结果投影为 JSON；错误统一走 `g0_core.http.errors` 的错误信封与中间件。
路径参数 `{key}` 由 aiohttp 解析到 `request.match_info["key"]`。
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from aiohttp import web

from g0_core.db import Database
from g0_core.http.errors import json_error
from g0_core.http.routes import Access, RouteSpec
from g1_prompt import registry as prompt_registry
from g2_model import (
    ChannelService,
    ModelService,
    MonitorService,
    UsageService,
    normalize_days,
)
from g2_presets import PresetService

from .errors import failure_view


async def _body(request: web.Request, *, allow_empty: bool = False) -> dict[str, Any]:
    raw = await request.read()
    if not raw:
        if allow_empty:
            return {}
        raise _InvalidBody()
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise _InvalidBody() from exc
    if not isinstance(value, dict):
        raise _InvalidBody()
    return value


class _InvalidBody(Exception):
    pass


def _wrap(handler: Any) -> Any:
    async def wrapped(request: web.Request) -> web.StreamResponse:
        """统一把 _InvalidBody 与领域错误映射成错误信封。"""
        try:
            response: web.StreamResponse = await handler(request)
            return response
        except _InvalidBody:
            return json_error("bad_request", "invalid JSON body", 400)
        except Exception as exc:  # noqa: BLE001 - 边界统一映射
            view = failure_view(exc)
            return json_error(view.code, view.message, view.status)

    wrapped.__name__ = getattr(handler, "__name__", "handler")
    return wrapped


def _query_int(request: web.Request, name: str, default: int) -> int:
    raw = request.query.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _page(request: web.Request, *, size_fallback: int = 20) -> tuple[int, int]:
    page = _query_int(request, "page", 1)
    size = _query_int(request, "size", 0)
    if size == 0:
        size = _query_int(request, "page_size", 0) or _query_int(request, "limit", size_fallback)
    return page, size


# ── 渠道 ─────────────────────────────────────────────────


MODELS_DB_KEY: web.AppKey[Database] = web.AppKey("kymido.models_db", Database)


def _channels(request: web.Request) -> ChannelService:
    return ChannelService(request.app[MODELS_DB_KEY])


def _models(request: web.Request) -> ModelService:
    return ModelService(request.app[MODELS_DB_KEY])


def _monitor(request: web.Request) -> MonitorService:
    return MonitorService(request.app[MODELS_DB_KEY])


def _usage(request: web.Request) -> UsageService:
    return UsageService(request.app[MODELS_DB_KEY])


def _presets(request: web.Request) -> PresetService:
    return PresetService(request.app[MODELS_DB_KEY])


async def handle_list_channels(request: web.Request) -> web.StreamResponse:
    """GET /api/channel：分页列出渠道。"""
    page, size = _page(request)
    return web.json_response(_channels(request).list_page(page, size).to_dict())


async def handle_get_channel(request: web.Request) -> web.StreamResponse:
    """GET /api/channel/{key}：渠道详情。"""
    view = _channels(request).get(request.match_info["key"])
    if view is None:
        return json_error("not_found", "channel not found", 404)
    return web.json_response(view.to_dict())


async def handle_create_channel(request: web.Request) -> web.StreamResponse:
    """POST /api/channel：创建渠道（201）。"""
    view = _channels(request).create(await _body(request))
    return web.json_response(view.to_dict(), status=201)


async def handle_update_channel(request: web.Request) -> web.StreamResponse:
    """PUT /api/channel/{key}：更新渠道。"""
    view = _channels(request).update(request.match_info["key"], await _body(request))
    return web.json_response(view.to_dict())


async def handle_delete_channel(request: web.Request) -> web.StreamResponse:
    """DELETE /api/channel/{key}：删除渠道（204）。"""
    removed = _channels(request).remove(request.match_info["key"])
    if not removed:
        return json_error("not_found", "channel not found", 404)
    return web.Response(status=204)


async def handle_fetch_channel_models(request: web.Request) -> web.StreamResponse:
    """POST /api/channel/fetch_models：从上游 /models 拉取模型列表。"""
    body = await _body(request)
    service = _monitor(request)
    channel_key = body.get("channel_key")
    if channel_key and isinstance(channel_key, str):
        channel = _channels(request).get(channel_key)
        if channel is None:
            return json_error("not_found", "channel not found", 404)
        channel_type = body.get("channel_type") or channel.channel_type
        base_url = body.get("base_url") or channel.base_url
        api_key = body.get("api_key") or (channel.keys[0] if channel.keys else "")
        settings = body["settings"] if "settings" in body else channel.settings
    else:
        channel_type = body.get("channel_type") or "openai"
        base_url = body.get("base_url") or ""
        api_key = body.get("api_key") or ""
        settings = body.get("settings")
    if not base_url:
        return json_error("bad_request", "base_url required", 400)
    models = service.fetch_models_with(channel_type, base_url, api_key, settings)
    return web.json_response({"models": models})


# ── 模型 ─────────────────────────────────────────────────


async def handle_list_models(request: web.Request) -> web.StreamResponse:
    """GET /api/models：分页列出模型。"""
    page, size = _page(request)
    return web.json_response(_models(request).list_page(False, page, size).to_dict())


async def handle_create_model(request: web.Request) -> web.StreamResponse:
    """POST /api/models：创建模型别名（201）。"""
    view = _models(request).create(await _body(request))
    return web.json_response(view.to_dict(), status=201)


async def handle_update_model(request: web.Request) -> web.StreamResponse:
    """PUT /api/models/{key}：更新模型。"""
    view = _models(request).update(request.match_info["key"], await _body(request))
    return web.json_response(view.to_dict())


async def handle_delete_model(request: web.Request) -> web.StreamResponse:
    """DELETE /api/models/{key}：删除模型（204）。"""
    removed = _models(request).remove(request.match_info["key"])
    if not removed:
        return json_error("not_found", "model not found", 404)
    return web.Response(status=204)


# ── 探活 ─────────────────────────────────────────────────


async def handle_monitor_overview(request: web.Request) -> web.StreamResponse:
    """GET /api/monitor：各渠道近 N 天探活可用性概览。"""
    page, size = _page(request)
    days = normalize_days(request.query.get("days"))
    return web.json_response(_monitor(request).availability(days, page, size))


async def handle_monitor_history(request: web.Request) -> web.StreamResponse:
    """GET /api/monitor/{key}：单渠道可用性与探活历史。"""
    page, size = _page(request, size_fallback=30)
    days = normalize_days(request.query.get("days"))
    view = _monitor(request).channel_view(request.match_info["key"], days, page, size)
    if view is None:
        return json_error("not_found", "channel not found", 404)
    return web.json_response(view)


async def handle_monitor_probe(request: web.Request) -> web.StreamResponse:
    """POST /api/monitor/{key}：触发一次手动探活并记录。"""
    body = await _body(request, allow_empty=True)
    model = body.get("model")
    prompt = body.get("prompt")
    result = _monitor(request).probe(
        request.match_info["key"],
        model if isinstance(model, str) else None,
        prompt if isinstance(prompt, str) else None,
    )
    return web.json_response(asdict(result))


async def handle_monitor_probe_draft(request: web.Request) -> web.StreamResponse:
    """POST /api/monitor/probe：用表单当前值探活一次（不写渠道历史）。"""
    body = await _body(request)
    channel_type = body.get("channel_type") or "openai"
    base_url = body.get("base_url") or ""
    api_key = body.get("api_key") or ""
    model = body.get("model")
    settings = body.get("settings")
    prompt = body.get("prompt")
    if not isinstance(channel_type, str) or not isinstance(base_url, str) or not isinstance(api_key, str):
        return json_error("bad_request", "invalid probe body", 400)
    if not base_url:
        return json_error("bad_request", "base_url required", 400)
    result = _monitor(request).probe_credentials(
        channel_type,
        base_url,
        api_key,
        model if isinstance(model, str) else None,
        settings,
        prompt if isinstance(prompt, str) else None,
    )
    return web.json_response(asdict(result))


# ── 用量日志 ──────────────────────────────────────────────


async def handle_log_trend(request: web.Request) -> web.StreamResponse:
    """GET /api/log/trend：按小时/天分桶的用量趋势。"""
    granularity = request.query.get("granularity", "hour")
    start = request.query.get("start")
    end = request.query.get("end")
    return web.json_response(_usage(request).trend(granularity, start, end))


async def handle_log_top(request: web.Request) -> web.StreamResponse:
    """GET /api/log/top：按 user/model 的用量排行。"""
    by = request.query.get("by", "user")
    limit = _query_int(request, "limit", 50)
    start = request.query.get("start")
    end = request.query.get("end")
    return web.json_response(_usage(request).top(by, limit, start, end))


async def handle_log_channel_stats(request: web.Request) -> web.StreamResponse:
    """GET /api/log/channel-stats：按渠道聚合的用量统计。"""
    return web.json_response(_usage(request).channel_stats())


# ── 预设 ─────────────────────────────────────────────────


async def handle_list_presets(request: web.Request) -> web.StreamResponse:
    """GET /api/presets：预设列表（可按 kind 过滤）。"""
    page, size = _page(request)
    kind = request.query.get("kind", "")
    return web.json_response(_presets(request).list_page(kind, page, size).to_dict())


async def handle_create_preset(request: web.Request) -> web.StreamResponse:
    """POST /api/presets：创建预设（201）。"""
    body = await _body(request)
    kind = body.get("kind")
    name = body.get("name")
    if not (isinstance(kind, str) and isinstance(name, str)):
        raise _InvalidBody()
    preset_body = body.get("body", "")
    format_ = body.get("format", "text")
    if not isinstance(preset_body, str) or not isinstance(format_, str):
        raise _InvalidBody()
    view = _presets(request).create(kind, name, preset_body, format_)
    return web.json_response(view.to_dict(), status=201)


async def handle_update_preset(request: web.Request) -> web.StreamResponse:
    """PUT /api/presets/{key}：更新预设。"""
    body = await _body(request)
    name = body.get("name")
    preset_body = body.get("body")
    format_ = body.get("format")
    for value in (name, preset_body, format_):
        if value is not None and not isinstance(value, str):
            raise _InvalidBody()
    view = _presets(request).update(request.match_info["key"], name, preset_body, format_)
    return web.json_response(view.to_dict())


async def handle_delete_preset(request: web.Request) -> web.StreamResponse:
    """DELETE /api/presets/{key}：删除预设（204）。"""
    removed = _presets(request).remove(request.match_info["key"])
    if not removed:
        return json_error("not_found", "preset not found", 404)
    return web.Response(status=204)


async def handle_reload_prompts(request: web.Request) -> web.StreamResponse:
    """POST /api/prompts/reload：清 prompt 注册表缓存，下次取用时重读磁盘。

    开发用：改完 src/g1_prompt/prompts/*.md 不用重启进程。返回当前 key 数与
    路径，方便确认改动被加载了哪些。
    """
    del request
    prompt_registry.reload()
    loaded = prompt_registry.load()
    return web.json_response({"keys": len(loaded), "path": str(prompt_registry.PROMPTS_DIR)})


ROUTES: tuple[RouteSpec, ...] = (
    RouteSpec("GET", "/api/channel", _wrap(handle_list_channels), Access.ADMIN),
    RouteSpec("GET", "/api/channel/{key}", _wrap(handle_get_channel), Access.ADMIN),
    RouteSpec("POST", "/api/channel", _wrap(handle_create_channel), Access.ADMIN),
    RouteSpec("PUT", "/api/channel/{key}", _wrap(handle_update_channel), Access.ADMIN),
    RouteSpec("DELETE", "/api/channel/{key}", _wrap(handle_delete_channel), Access.ADMIN),
    RouteSpec("POST", "/api/channel/fetch_models", _wrap(handle_fetch_channel_models), Access.ADMIN),
    RouteSpec("GET", "/api/models", _wrap(handle_list_models), Access.ADMIN),
    RouteSpec("POST", "/api/models", _wrap(handle_create_model), Access.ADMIN),
    RouteSpec("PUT", "/api/models/{key}", _wrap(handle_update_model), Access.ADMIN),
    RouteSpec("DELETE", "/api/models/{key}", _wrap(handle_delete_model), Access.ADMIN),
    RouteSpec("GET", "/api/monitor", _wrap(handle_monitor_overview), Access.ADMIN),
    RouteSpec("GET", "/api/monitor/{key}", _wrap(handle_monitor_history), Access.ADMIN),
    RouteSpec("POST", "/api/monitor/probe", _wrap(handle_monitor_probe_draft), Access.ADMIN),
    RouteSpec("POST", "/api/monitor/{key}", _wrap(handle_monitor_probe), Access.ADMIN),
    RouteSpec("GET", "/api/log/trend", _wrap(handle_log_trend), Access.ADMIN),
    RouteSpec("GET", "/api/log/top", _wrap(handle_log_top), Access.ADMIN),
    RouteSpec("GET", "/api/log/channel-stats", _wrap(handle_log_channel_stats), Access.ADMIN),
    RouteSpec("GET", "/api/presets", _wrap(handle_list_presets), Access.ADMIN),
    RouteSpec("POST", "/api/presets", _wrap(handle_create_preset), Access.ADMIN),
    RouteSpec("PUT", "/api/presets/{key}", _wrap(handle_update_preset), Access.ADMIN),
    RouteSpec("DELETE", "/api/presets/{key}", _wrap(handle_delete_preset), Access.ADMIN),
    RouteSpec("POST", "/api/prompts/reload", _wrap(handle_reload_prompts), Access.ADMIN),
)
