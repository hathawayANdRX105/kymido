"""g3_router —— Harness HTTP 适配边界（aiohttp 路由表 + NDJSON prompt 流）。

领域状态与持久化归 g2_harness_runtime；本包只做路由、视图投影与流适配。
"""

from . import admin_routes, authz, data_routes, errors, event, harness_routes, runtime, stream, views
from .admin_routes import ROUTES as ADMIN_ROUTES
from .authz import Forbidden, Unavailable, require_runtime
from .data_routes import FORWARDER_KEY, ROUTES as DATA_ROUTES
from .errors import FailureCode, FailureView, failure_view
from .harness_routes import ROUTES as HARNESS_ROUTES
from .runtime import RouterRuntime, StreamBusy, UnknownSession, parse_session_id
from .stream import PromptStream
from .views import directories, git_root, history, sessions, workspaces
