"""Harness HTTP 路由：把嵌入的 Host 投影成前端契约（aiohttp 路由表）。

所有 handler 直接收 aiohttp 的 `web.Request`，返回 aiohttp 响应；访问级别挂在
`RouteSpec.access` 上由 `g0_core.http.auth` 的鉴权中间件读取。请求体用 `match`
按形状解构，响应形状与 `ui/api/harness.ts` 对齐。
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Any

from aiohttp import web

from g0_core.http.auth import ROLE_KEY, USER_KEY
from g0_core.http.errors import json_error
from g0_core.http.responses import stream_response
from g0_core.http.routes import Access, RouteSpec

from . import views
from .authz import require_runtime
from .errors import FailureView, failure_view
from .runtime import RouterRuntime, parse_session_id
from .stream import PromptStream

HARNESS_RUNTIME_KEY: web.AppKey[Any] = web.AppKey("kymido.harness_runtime", object)

RouteHandler = Callable[[web.Request], Awaitable[web.StreamResponse]]


class SessionAction(StrEnum):
    """`/api/harness/session/*` 的动作；路径最后一段即动作名。"""

    RENAME = "rename"
    ARCHIVE = "archive"
    UNARCHIVE = "unarchive"
    PIN = "pin"
    UNPIN = "unpin"
    DELETE = "delete"
    HISTORY = "history"
    READ = "read"


def _failure(error: FailureView) -> web.Response:
    return json_error(error.code, error.message, error.status)


def _runtime(request: web.Request) -> RouterRuntime:
    """取出并鉴权 Harness runtime；失败直接抛内部异常交给 handler 统一映射。"""
    return require_runtime(request.app.get(HARNESS_RUNTIME_KEY), request.get(USER_KEY), request.get(ROLE_KEY))


class BadRequest(Exception):
    """请求体形状不合法（400 信封）。"""

    def __init__(self, message: str = "invalid JSON body") -> None:
        super().__init__(message)
        self.message = message


async def _json(request: web.Request, *, allow_empty: bool = False) -> object:
    """读取并解析 JSON 请求体；空体在 allow_empty 时视为 `{}`。"""
    raw = await request.read()
    if not raw:
        if allow_empty:
            return {}
        raise BadRequest()
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise BadRequest() from exc


def _wrap(handler: RouteHandler) -> RouteHandler:
    """统一错误映射：把内部异常变成 `{"code","message"}` 信封。"""

    async def wrapped(request: web.Request) -> web.StreamResponse:
        """统一错误映射：把内部异常变成 `{"code","message"}` 信封。"""
        try:
            response: web.StreamResponse = await handler(request)
            return response
        except BadRequest as exc:
            return json_error("bad_request", exc.message, 400)
        except Exception as exc:  # noqa: BLE001 - 边界统一映射
            return _failure(failure_view(exc))

    wrapped.__name__ = getattr(handler, "__name__", "handler")
    return wrapped


# ── 状态与会话 ────────────────────────────────────────────


async def handle_status(request: web.Request) -> web.StreamResponse:
    """GET /api/harness/status：Harness 开关、连接态与当前会话号。"""
    runtime = _runtime(request)
    status = runtime.host.status()
    return web.json_response({"enabled": True, "connected": True, "session_id": None if status.session_id is None else str(status.session_id)})


async def handle_session(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session：新建会话并返回会话号与 cwd。"""
    runtime = _runtime(request)
    body = await _json(request, allow_empty=True)
    if not isinstance(body, dict):
        raise BadRequest()
    cwd = body.get("cwd")
    title = body.get("title")
    if not isinstance(cwd, str | None) or not isinstance(title, str | None):
        raise BadRequest()
    session_id = runtime.host.create_session(cwd, title)
    return web.json_response({"session_id": str(session_id), "cwd": cwd or runtime.host.cwd})


async def handle_sessions(request: web.Request) -> web.StreamResponse:
    """GET /api/harness/sessions：会话列表（前端 WireSession 形状）。"""
    runtime = _runtime(request)
    return web.json_response({"sessions": views.sessions(runtime.host)})


def _opt_str(value: object, default: str | None = None) -> str | None:
    """JSON 值当可选字符串读：非字符串返回 default。"""
    return value if isinstance(value, str) else default


def _context_window(value: object) -> int:
    """JSON 数值当上下文窗口读：非数值（含 bool）返回 0。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    return 0


def _session_id_from(body: object) -> int:
    """从请求体取 `session_id`（字符串数字）；缺失或非法抛 BadRequest。"""
    if isinstance(body, dict) and isinstance(body.get("session_id"), str):
        return parse_session_id(body["session_id"])
    raise BadRequest()


async def handle_session_action(request: web.Request, action: SessionAction) -> web.StreamResponse:
    """统一处理 `/api/harness/session/*`：按 action 调 Host 对应方法。"""
    runtime = _runtime(request)
    body = await _json(request)
    session_id = _session_id_from(body)
    match action:
        case SessionAction.RENAME:
            if isinstance(body, dict) and isinstance(body.get("title"), str):
                runtime.host.rename_session(session_id, body["title"])
            else:
                raise BadRequest()
        case SessionAction.ARCHIVE:
            runtime.host.set_archived(session_id, True)
        case SessionAction.UNARCHIVE:
            runtime.host.set_archived(session_id, False)
        case SessionAction.PIN:
            runtime.host.set_pinned(session_id, True)
        case SessionAction.UNPIN:
            runtime.host.set_pinned(session_id, False)
        case SessionAction.DELETE:
            runtime.host.delete_session(session_id)
        case SessionAction.READ:
            runtime.host.acknowledge_session(session_id)
        case SessionAction.HISTORY:
            return web.json_response({"messages": views.history(runtime.host, session_id)})
    return web.json_response({})


async def handle_rename(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/rename：改会话标题。"""
    return await handle_session_action(request, SessionAction.RENAME)


async def handle_archive(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/archive：归档会话（快照压缩落冷文件）。"""
    return await handle_session_action(request, SessionAction.ARCHIVE)


async def handle_unarchive(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/unarchive：恢复已归档会话。"""
    return await handle_session_action(request, SessionAction.UNARCHIVE)


async def handle_pin(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/pin：置顶会话。"""
    return await handle_session_action(request, SessionAction.PIN)


async def handle_unpin(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/unpin：取消置顶。"""
    return await handle_session_action(request, SessionAction.UNPIN)


async def handle_delete(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/delete：删除已归档会话。"""
    return await handle_session_action(request, SessionAction.DELETE)


async def handle_history(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/history：会话历史消息投影。"""
    return await handle_session_action(request, SessionAction.HISTORY)


async def handle_entry_detail(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/entry：按条目 seq 取全文（history 只带预览）。"""
    runtime = _runtime(request)
    body = await _json(request)
    session_id = _session_id_from(body)
    seq = body.get("seq") if isinstance(body, dict) else None
    if not isinstance(seq, int) or isinstance(seq, bool) or seq <= 0:
        raise BadRequest()
    detail = views.entry_detail(runtime.host, session_id, seq)
    if detail is None:
        return json_error("not_found", "entry not found", 404)
    return web.json_response(detail)


async def handle_read(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/read：清除会话的未读终态（acknowledge）。"""
    return await handle_session_action(request, SessionAction.READ)


def _session_and_seq(body: object) -> tuple[int, int]:
    """从请求体取 `{session_id, seq}`；缺失或类型不符抛 BadRequest。"""
    if not isinstance(body, dict):
        raise BadRequest()
    raw_id = body.get("session_id")
    raw_seq = body.get("seq")
    if not isinstance(raw_id, str) or not (isinstance(raw_seq, int) and not isinstance(raw_seq, bool)):
        raise BadRequest()
    return parse_session_id(raw_id), raw_seq


async def handle_checkout(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/checkout：会话内切换分支，`seq` 指向目标分支上的任意条目。"""
    runtime = _runtime(request)
    session_id, seq = _session_and_seq(await _json(request))
    runtime.host.checkout_session(session_id, seq)
    return web.json_response({})


async def handle_rewind(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/rewind：回到当前路径上的 `seq`（0 表示空会话）。"""
    runtime = _runtime(request)
    session_id, seq = _session_and_seq(await _json(request))
    runtime.host.rewind_session(session_id, seq)
    return web.json_response({})


async def handle_fork(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/session/fork：会话分叉，返回新会话 id。"""
    runtime = _runtime(request)
    body = await _json(request)
    if not isinstance(body, dict):
        raise BadRequest()
    raw_id = body.get("session_id")
    if not isinstance(raw_id, str):
        raise BadRequest()
    seq = body.get("seq")
    if seq is not None and not (isinstance(seq, int) and not isinstance(seq, bool)):
        raise BadRequest()
    title = body.get("title")
    if title is not None and not isinstance(title, str):
        raise BadRequest()
    session_id = parse_session_id(raw_id)
    forked = runtime.host.fork_session(session_id, seq, title)
    return web.json_response({"session_id": str(forked)})


# ── 工作区与目录 ──────────────────────────────────────────


async def handle_workspaces(request: web.Request) -> web.StreamResponse:
    """GET /api/harness/workspaces：工作区列表。"""
    runtime = _runtime(request)
    return web.json_response({"workspaces": views.workspaces(runtime.host)})


async def handle_workspace_create(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/workspaces：登记/复用工作区路径。"""
    runtime = _runtime(request)
    match await _json(request):
        case {"path": str() as path, "title": title} if path and isinstance(title, str | None):
            pass
        case {"path": str() as path} if path:
            title = None
        case _:
            raise BadRequest()
    workspace = runtime.host.ensure_workspace(path, title)
    return web.json_response({"workspaceId": str(workspace.id), "path": workspace.path, "title": workspace.title})


async def handle_directories(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/dirs：浏览 home 内的子目录。"""
    runtime = _runtime(request)
    match await _json(request, allow_empty=True):
        case {"path": str() as path}:
            listing = runtime.host.list_directories(path)
        case {"path": None} | {}:
            listing = runtime.host.list_directories(None)
        case _:
            raise BadRequest()
    return web.json_response(views.directories(listing))


# ── 最近使用的目录 ─────────────────────────────────────


async def handle_recent_dirs(request: web.Request) -> web.StreamResponse:
    """GET /api/harness/recent-dirs：最近使用的目录，最近使用优先。"""
    runtime = _runtime(request)
    return web.json_response({"dirs": runtime.host.list_recent_dirs()})


async def handle_recent_dir_remember(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/recent-dirs/remember：把目录抬到列表顶部。"""
    runtime = _runtime(request)
    body = await _json(request)
    if not (isinstance(body, dict) and isinstance(body.get("path"), str) and body["path"]):
        raise BadRequest()
    runtime.host.remember_recent_dir(body["path"])
    return web.json_response({"dirs": runtime.host.list_recent_dirs()})


async def handle_recent_dir_forget(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/recent-dirs/forget：从列表删掉一个目录（长按删除）。"""
    runtime = _runtime(request)
    body = await _json(request)
    if not (isinstance(body, dict) and isinstance(body.get("path"), str) and body["path"]):
        raise BadRequest()
    runtime.host.forget_recent_dir(body["path"])
    return web.json_response({"dirs": runtime.host.list_recent_dirs()})


# ── 对话 ─────────────────────────────────────────────────


async def handle_prompt(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/prompt：发起一个 turn，NDJSON 流式返回事件。"""
    runtime = _runtime(request)
    body = await _json(request)
    if not (isinstance(body, dict) and isinstance(body.get("session_id"), str) and isinstance(body.get("text"), str)):
        raise BadRequest()
    session_id = body["session_id"]
    text = body["text"]
    rest = {key: value for key, value in body.items() if key not in ("session_id", "text")}
    stream = PromptStream.create(
        runtime,
        session_id,
        _opt_str(rest.get("cwd")),
        text,
        _opt_str(rest.get("model")) or "",
        _opt_str(rest.get("thinking")) or "",
        _context_window(rest.get("context_window")),
    )
    stream.start(asyncio.get_running_loop())
    return await stream_response(request, "application/x-ndjson", stream.iter_lines())


async def handle_cancel(request: web.Request) -> web.StreamResponse:
    """POST /api/harness/cancel：取消指定会话正在运行的 turn。"""
    runtime = _runtime(request)
    body = await _json(request)
    if not (isinstance(body, dict) and isinstance(body.get("session_id"), str)):
        raise BadRequest()
    runtime.cancel(body["session_id"])
    return web.Response(status=204)


ROUTES: tuple[RouteSpec, ...] = (
    RouteSpec("GET", "/api/harness/status", _wrap(handle_status), Access.USER),
    RouteSpec("POST", "/api/harness/session", _wrap(handle_session), Access.USER),
    RouteSpec("GET", "/api/harness/sessions", _wrap(handle_sessions), Access.USER),
    RouteSpec("POST", "/api/harness/session/rename", _wrap(handle_rename), Access.USER),
    RouteSpec("POST", "/api/harness/session/archive", _wrap(handle_archive), Access.USER),
    RouteSpec("POST", "/api/harness/session/unarchive", _wrap(handle_unarchive), Access.USER),
    RouteSpec("POST", "/api/harness/session/pin", _wrap(handle_pin), Access.USER),
    RouteSpec("POST", "/api/harness/session/unpin", _wrap(handle_unpin), Access.USER),
    RouteSpec("POST", "/api/harness/session/delete", _wrap(handle_delete), Access.USER),
    RouteSpec("POST", "/api/harness/session/history", _wrap(handle_history), Access.USER),
    RouteSpec("POST", "/api/harness/session/entry", _wrap(handle_entry_detail), Access.USER),
    RouteSpec("POST", "/api/harness/session/read", _wrap(handle_read), Access.USER),
    RouteSpec("POST", "/api/harness/session/checkout", _wrap(handle_checkout), Access.USER),
    RouteSpec("POST", "/api/harness/session/rewind", _wrap(handle_rewind), Access.USER),
    RouteSpec("POST", "/api/harness/session/fork", _wrap(handle_fork), Access.USER),
    RouteSpec("GET", "/api/harness/workspaces", _wrap(handle_workspaces), Access.USER),
    RouteSpec("POST", "/api/harness/workspaces", _wrap(handle_workspace_create), Access.USER),
    RouteSpec("POST", "/api/harness/dirs", _wrap(handle_directories), Access.USER),
    RouteSpec("GET", "/api/harness/recent-dirs", _wrap(handle_recent_dirs), Access.USER),
    RouteSpec("POST", "/api/harness/recent-dirs/remember", _wrap(handle_recent_dir_remember), Access.USER),
    RouteSpec("POST", "/api/harness/recent-dirs/forget", _wrap(handle_recent_dir_forget), Access.USER),
    RouteSpec("POST", "/api/harness/prompt", _wrap(handle_prompt), Access.USER),
    RouteSpec("POST", "/api/harness/cancel", _wrap(handle_cancel), Access.USER),
)

routes = ROUTES
