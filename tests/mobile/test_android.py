"""Android 宿主入口：目录布局、密钥持久化、装配参数与进程内起停。"""

from __future__ import annotations

import json
import os
import stat
import urllib.request
from pathlib import Path

from mobile import android


def _open(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, object]]:
    """GET 一个本地地址并返回状态码与 JSON 正文。"""
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=10) as response:
        body = response.read().decode("utf-8")
    return response.status, json.loads(body)


def test_layout_creates_the_three_data_dirs(tmp_path: Path) -> None:
    """数据根下建 server/harness/workspace 三处；workspace 是工具的会话 cwd。"""
    layout = android.AndroidLayout.create(str(tmp_path / "app-data"))
    assert layout.workspace == str(tmp_path / "app-data" / "workspace")
    for directory in (layout.workspace, tmp_path / "app-data" / "server", tmp_path / "app-data" / "harness"):
        assert Path(directory).is_dir()


def test_jwt_secret_is_created_once_and_private(tmp_path: Path) -> None:
    """JWT 密钥只在缺失时生成，之后复用同一个值，文件权限 0600。"""
    first = android.load_or_create_jwt_secret(str(tmp_path / "jwt"))
    second = android.load_or_create_jwt_secret(str(tmp_path / "jwt"))
    assert first and first == second and len(first) == 64
    mode = os.stat(tmp_path / "jwt").st_mode
    assert stat.S_IMODE(mode) == 0o600

    # 空文件（异常写入）也算缺失：重新生成而不是返回空串，避免启动即失败。
    (tmp_path / "empty").write_text("", encoding="utf-8")
    assert android.load_or_create_jwt_secret(str(tmp_path / "empty"))


def test_resolve_web_root_finds_the_built_frontend_or_empty() -> None:
    """探测到含 index.html 的构建产物就返回它，否则空串（不挂静态前端）。"""
    assert android.resolve_web_root("/given/path") == "/given/path"
    built = android.resolve_web_root()
    if built:
        assert (Path(built) / "index.html").is_file()


def test_android_env_selects_local_listen_and_sandbox_preset(tmp_path: Path) -> None:
    """Android 形态的配置：只监听 127.0.0.1、启用 Harness、工具预设 sandbox、cwd 是工作区。"""
    layout = android.AndroidLayout.create(str(tmp_path))
    env = android.android_env(layout, 39123)
    assert env["KYMIDO_LISTEN"] == "127.0.0.1:39123"
    assert env["KYMIDO_HARNESS_PRESET"] == "sandbox"
    assert env["KYMIDO_HARNESS_ENABLED"] == "true"
    assert env["KYMIDO_HARNESS_CWD"] == layout.workspace
    assert env["KYMIDO_DATA_DIR"] == layout.data_dir
    assert env["KYMIDO_JWT_SECRET"]


def test_start_serves_harness_routes_in_process_and_stops(tmp_path: Path) -> None:
    """start 后本机可请求 /healthz 与 /api/harness/status；stop 后进程内服务结束。"""
    port = android.start(str(tmp_path / "data"), port=0)
    try:
        assert 1024 <= port <= 65535 and android.is_running()
        status, body = _open(f"http://127.0.0.1:{port}/healthz")
        assert status == 200 and body == {"status": "ok"}
        status, body = _open(f"http://127.0.0.1:{port}/api/harness/status", {"Authorization": "Bearer dev"})
        assert status == 200 and body["enabled"] is True
        # 重复 start 不重开服务，返回同一端口（Kotlin 侧可能多次进入）。
        assert android.start(str(tmp_path / "data"), port=0) == port
    finally:
        android.stop()
    assert not android.is_running()
