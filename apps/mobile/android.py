"""Android 宿主入口：在 Chaquopy 进程内起同一个单服务，供 WebView 打 127.0.0.1。

与 `mobile.main` 的区别只有装配参数，装配本身完全复用 `build_app`：

- 工具集用 `sandbox` 预设（read / write / grep）：APK 内的进程不能 exec 系统 shell，
  `shell` 工具在这里没有实现路径，见 `g1_harness_tools.preset`。
- 会话工作目录固定为 app 私有目录下的 workspace：工具的越界拒绝由
  `g1_harness_tools.paths.resolve_in_cwd` 保证，沙箱边界就是这里的 cwd。
- 只监听 127.0.0.1，本机独占；认证仍是 `LocalAuth` 桩（任意 Bearer 视为本地 root），
  所以持久化的 JWT 密钥只为将来真认证留位，当前不提供任何实际保护。
"""

from __future__ import annotations

import asyncio
import os
import secrets
import threading
from dataclasses import dataclass
from pathlib import Path

from aiohttp import web

from .main import build_app

DEFAULT_PORT = 39080
WORKSPACE_DIR_NAME = "workspace"
JWT_FILE_NAME = "jwt_secret"


@dataclass(frozen=True, slots=True)
class AndroidLayout:
    """app 私有目录下的固定布局：数据根、会话工作区、静态前端根与 JWT 文件。"""

    data_dir: str
    web_root: str
    workspace: str
    jwt_file: str

    @classmethod
    def create(cls, data_dir: str, web_root: str = "") -> AndroidLayout:
        """按数据根建目录并给出各路径；web_root 为空时自动探测静态前端位置。"""
        root = os.path.abspath(data_dir)
        workspace = os.path.join(root, WORKSPACE_DIR_NAME)
        os.makedirs(workspace, exist_ok=True)
        os.makedirs(os.path.join(root, "server"), exist_ok=True)
        os.makedirs(os.path.join(root, "harness"), exist_ok=True)
        return cls(
            data_dir=root,
            web_root=resolve_web_root(web_root),
            workspace=workspace,
            jwt_file=os.path.join(root, JWT_FILE_NAME),
        )


def resolve_web_root(explicit: str = "") -> str:
    """静态前端根：显式值优先，其次 APK 内的 web/dist，再次仓库内的构建产物。

    APK 里 Python 源码与数据文件按原树解包，`web/dist` 是本模块目录的同级数据目录；
    开发期（Termux 直接跑源码）它在 `apps/mobile/web/dist`。探测不到时返回空串，
    `create_app` 因此不挂静态前端，只服务 API。
    """
    if explicit:
        return explicit
    dist = Path(__file__).resolve().parent / "web" / "dist"
    return str(dist) if (dist / "index.html").is_file() else ""


def load_or_create_jwt_secret(jwt_file: str) -> str:
    """读取持久化 JWT 密钥；不存在时生成并写入（0600）。

    当前 `LocalAuth` 桩完全不使用它：每个安装实例持有一个稳定密钥，只为替换成真实
    认证后不再需要重新签发。
    """
    path = Path(jwt_file)
    if path.is_file():
        stored = path.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    value = secrets.token_hex(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")
    os.chmod(path, 0o600)
    return value


def android_env(layout: AndroidLayout, port: int) -> dict[str, str]:
    """装配 Android 形态的进程配置：本机监听、sandbox 工具预设与工作区。"""
    return {
        "KYMIDO_LISTEN": f"127.0.0.1:{port}",
        "KYMIDO_DATA_DIR": layout.data_dir,
        "KYMIDO_WEB_ROOT": layout.web_root,
        "KYMIDO_JWT_SECRET": load_or_create_jwt_secret(layout.jwt_file),
        "KYMIDO_HARNESS_ENABLED": "true",
        "KYMIDO_HARNESS_CWD": layout.workspace,
        "KYMIDO_HARNESS_PRESET": "sandbox",
    }


class ServerHandle:
    """在后台线程里跑 aiohttp：`start` 返回即监听就绪，`stop` 收尾并退出循环。"""

    def __init__(self, app: web.Application, host: str, port: int) -> None:
        """保存应用与监听地址；尚未启动。"""
        self._app = app
        self._host = host
        self._port = port
        self._loop = None
        self._runner = None
        self._thread = None

    def start(self, timeout_seconds: float = 30.0) -> int:
        """启动服务线程，返回实际监听端口（port 为 0 时由系统选号）。"""
        if self._thread is not None:
            return self._port
        ready = threading.Event()
        failure: list[BaseException] = []

        def run() -> None:
            """线程主体：建事件循环、起 runner，就绪后一直跑到 stop。"""
            loop = asyncio.new_event_loop()
            self._loop = loop
            asyncio.set_event_loop(loop)
            try:
                runner = web.AppRunner(self._app)
                self._runner = runner
                loop.run_until_complete(runner.setup())
                site = web.TCPSite(runner, self._host, self._port)
                loop.run_until_complete(site.start())
                bound = runner.addresses[0][1] if runner.addresses else self._port
                if self._port == 0:
                    self._port = int(bound)
                ready.set()
                loop.run_forever()
            except BaseException as exc:  # 启动失败要让调用方知道，不让线程静默死掉。
                failure.append(exc)
                ready.set()
            finally:
                if self._runner is not None:
                    try:
                        self._loop.run_until_complete(self._runner.cleanup())
                    except BaseException:
                        pass
                self._loop.close()

        thread = threading.Thread(target=run, name="kymido-android", daemon=True)
        self._thread = thread
        thread.start()
        if not ready.wait(timeout_seconds):
            raise TimeoutError("AndroidServerStartTimeout")
        if failure:
            raise failure[0]
        return self._port

    def stop(self) -> None:
        """结束事件循环并等线程收尾；未启动时无操作。"""
        thread = self._thread
        loop = self._loop
        if thread is None:
            return
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=10)
        self._thread = None
        self._loop = None
        self._runner = None


_handle: ServerHandle | None = None


def start(data_dir: str, web_root: str = "", port: int = DEFAULT_PORT) -> int:
    """Kotlin 侧入口：装配并启动单服务，返回实际监听端口。重复调用返回同一端口。"""
    global _handle
    if _handle is not None:
        return _handle.start()
    layout = AndroidLayout.create(data_dir, web_root)
    env = android_env(layout, port)
    app = build_app(env)
    _handle = ServerHandle(app, "127.0.0.1", port)
    return _handle.start()


def stop() -> None:
    """Kotlin 侧收尾：停止服务并释放运行时。"""
    global _handle
    if _handle is not None:
        _handle.stop()
        _handle = None


def is_running() -> bool:
    """服务是否已在跑（供 Kotlin 侧决定是否要重启）。"""
    return _handle is not None

