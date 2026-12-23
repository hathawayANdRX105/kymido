"""前端 API 契约核对：ui/api 调用的每个 /api 路径都必须有对应后端路由。"""

from __future__ import annotations

import re
from pathlib import Path

from g3_router import ADMIN_ROUTES, HARNESS_ROUTES

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_API_DIR = REPO_ROOT / "ui" / "api"

_PATH_LITERAL = re.compile(r"(['\"`])(/api/[^'\"`\s]*)\1")
_DYNAMIC_SEGMENT = re.compile(r"\$\{[^}]*\}")


def _normalize(path: str) -> str:
    """去掉查询串并把动态段（${...} / {key}）统一成 `{}`。"""
    base = path.split("?", 1)[0]
    collapsed = _DYNAMIC_SEGMENT.sub("{}", base)
    return re.sub(r"\{[^}]*\}", "{}", collapsed)


def _frontend_paths() -> set[str]:
    """ui/api/*.ts（不含测试文件）里出现的 /api 路径字面量。"""
    paths: set[str] = set()
    for path in sorted(UI_API_DIR.glob("*.ts")):
        if path.name.endswith("_test.ts"):
            continue
        for match in _PATH_LITERAL.finditer(path.read_text(encoding="utf-8")):
            paths.add(match.group(2))
    return paths


def test_every_frontend_api_path_has_backend_route() -> None:
    """前端 ui/api 使用的每个 /api 路径都能在后端路由表里找到（含 /healthz）。"""
    backend = {_normalize(route.path) for route in (*ADMIN_ROUTES, *HARNESS_ROUTES)}
    backend.add("/healthz")
    frontend = {_normalize(path) for path in _frontend_paths()}
    assert frontend, "expected ui/api endpoint literals"
    missing = sorted(frontend - backend)
    assert missing == []
