"""g3_router —— Harness HTTP 适配边界（aiohttp 路由表 + NDJSON prompt 流）。

领域状态与持久化归 g2_harness_runtime；本包只做路由、视图投影与流适配。
"""

from . import access, event, extension, model_routes, runtime, stream, views
from .access import FailureView, Forbidden, Unavailable, failure_view, require_runtime
from .extension import ROUTES, routes
from .model_routes import ROUTES as MODEL_ROUTES
from .runtime import RouterRuntime, StreamBusy, UnknownSession, parse_session_id
from .stream import PromptStream
from .views import directories, git_root, history, sessions, workspaces
