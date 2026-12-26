"""shell 进程执行与结果格式：超时、输出上限、退出码与 stderr 归并。"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from enum import Enum

from g0_core.harness_types.tool_contract import Call, Env, Result

from ..common.results import make_result

MAX_OUTPUT_BYTES = 32 * 1024
DEFAULT_TIMEOUT_MS = 180_000
MAX_TIMEOUT_MS = 600_000


class HostOs(Enum):
    """执行主机操作系统分类。"""
    LINUX = "linux"
    MACOS = "macos"
    WINDOWS = "windows"
    ANDROID = "android"
    IOS = "ios"
    OTHER = "other"


class Interpreter(Enum):
    """shell 解释器类型：bash / posix / powershell。"""
    BASH = "bash"
    POSIX = "posix"
    POWERSHELL = "powershell"


@dataclass(frozen=True, slots=True)
class Executable:
    """探测到的可执行解释器：绝对路径与类型。"""
    executable: str
    interpreter: Interpreter


def _decode_limited(data: bytes, limit: int) -> tuple[str, bool]:
    if len(data) <= limit:
        return data.decode("utf-8", "replace"), False
    text = data[:limit].decode("utf-8", "replace")
    return text, True


def _timeout_ms(call: Call) -> int:
    """调用可传 timeout（毫秒）覆盖默认 180000 毫秒（3 分钟）；非正数回落默认，超过上限按上限。"""
    try:
        args = json.loads(call.arguments)
    except (ValueError, TypeError):
        return DEFAULT_TIMEOUT_MS
    if not isinstance(args, dict):
        return DEFAULT_TIMEOUT_MS
    requested = args.get("timeout")
    if isinstance(requested, bool) or not isinstance(requested, int) or requested <= 0:
        return DEFAULT_TIMEOUT_MS
    return min(requested, MAX_TIMEOUT_MS)


def run_process(argv: list[str], env: Env, call: Call) -> Result:
    """在会话 cwd 下执行命令：返回 stdout，stderr 以 `[stderr]` 段附在末尾。"""
    timeout_ms = _timeout_ms(call)
    try:
        proc = subprocess.run(
            argv,
            cwd=env.cwd,
            capture_output=True,
            timeout=timeout_ms / 1000.0,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return make_result(call, f"command timed out after {timeout_ms}ms", failed=True)
    except FileNotFoundError:
        return make_result(call, f"command not found: {argv[0]}", failed=True)
    except OSError as exc:
        return make_result(call, f"failed to start command: {exc.strerror or exc}", failed=True)

    stdout, out_too_long = _decode_limited(proc.stdout, MAX_OUTPUT_BYTES)
    stderr, err_too_long = _decode_limited(proc.stderr, MAX_OUTPUT_BYTES)
    failed = proc.returncode != 0

    if out_too_long or err_too_long:
        detail = f"output exceeded {MAX_OUTPUT_BYTES // 1024} KiB"
        if proc.returncode != 0:
            detail = f"exit {proc.returncode}\n{detail}"
        return make_result(call, detail, failed=True)

    parts: list[str] = []
    if proc.returncode != 0:
        parts.append(f"exit {proc.returncode}\n")
    parts.append(stdout)
    if stderr:
        parts.append("\n[stderr]\n")
        parts.append(stderr)
    return make_result(call, "".join(parts), failed=failed)


def host_os() -> HostOs:
    """当前执行主机的操作系统分类（探测平台能力用）。"""
    import platform
    import sys

    system = platform.system()
    if system == "Android" or (system == "Linux" and hasattr(sys, "getandroidapilevel")):
        return HostOs.ANDROID
    if system == "Linux":
        return HostOs.LINUX
    if system == "Darwin":
        return HostOs.MACOS
    if system == "Windows":
        return HostOs.WINDOWS
    return HostOs.OTHER


def is_absolute(path: str) -> bool:
    """路径是否为绝对路径。"""
    return os.path.isabs(path)
