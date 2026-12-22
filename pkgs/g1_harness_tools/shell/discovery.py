"""分别探测不同命令语言：Bash/POSIX shell 与 PowerShell 7。

探测返回绝对路径与解释器类型；不支持的平台返回 None，不抛异常。
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping

from .execute import Executable, HostOs, Interpreter

PROBE_TIMEOUT_SECONDS = 2
PROBE_OUTPUT_LIMIT = 1024

_BASH_ARGS = ("-c", "exit 0")
_WINDOWS_BASH_ARGS = (
    "-c",
    'test -n "$BASH_VERSION" && case "$OSTYPE" in msys*|cygwin*|mingw*) exit 0 ;; *) exit 1 ;; esac',
)
_POWERSHELL_7_ARGS = (
    "-NoProfile",
    "-NonInteractive",
    "-Command",
    "if ($PSVersionTable.PSVersion.Major -lt 7) { exit 1 }",
)


def _split_path(value: str, windows: bool) -> list[str]:
    sep = ";" if windows else ":"
    return [entry for entry in value.split(sep) if entry]


def _join_windows(*parts: str) -> str:
    result = ""
    for part in parts:
        if not part:
            continue
        if result and result[-1] not in ("\\", "/"):
            result += "\\"
        normalized = part if not result else part.lstrip("\\/")
        result += normalized.replace("/", "\\")
    return result


def _path_candidates(path_value: str, executable: str, windows: bool) -> list[str]:
    if windows:
        return [_join_windows(entry, executable) for entry in _split_path(path_value, True)]
    return [os.path.join(entry, executable) for entry in _split_path(path_value, False)]


def _posix_bash_candidates(path_value: str, os_kind: HostOs) -> list[str]:
    candidates = _path_candidates(path_value, "bash", False)
    if os_kind is not HostOs.ANDROID:
        candidates += ["/usr/bin/bash", "/bin/bash"]
    if os_kind is HostOs.ANDROID:
        # Android 先用 Bash，再回退到系统 shell。
        candidates += ["/system/bin/sh"]
        candidates += _path_candidates(path_value, "sh", False)
    else:
        candidates += ["/usr/bin/sh", "/bin/sh"]
        candidates += _path_candidates(path_value, "sh", False)
    return candidates


def _windows_bash_candidates(environ: Mapping[str, str]) -> list[str]:
    candidates = _path_candidates(environ.get("PATH", ""), "bash.exe", True)
    for env_name, parts in (
        ("MSYS2_ROOT", ("usr", "bin", "bash.exe")),
        ("CYGWIN_HOME", ("bin", "bash.exe")),
    ):
        root = environ.get(env_name)
        if root:
            candidates.append(_join_windows(root, *parts))
    for env_name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        root = environ.get(env_name)
        if root:
            candidates.append(_join_windows(root, "Git", "bin", "bash.exe"))
            candidates.append(_join_windows(root, "Git", "usr", "bin", "bash.exe"))
            candidates.append(_join_windows(root, "msys64", "usr", "bin", "bash.exe"))
    local = environ.get("LOCALAPPDATA")
    if local:
        candidates.append(_join_windows(local, "Programs", "Git", "bin", "bash.exe"))
    candidates += [
        "C:\\msys64\\usr\\bin\\bash.exe",
        "C:\\tools\\msys64\\usr\\bin\\bash.exe",
        "C:\\cygwin64\\bin\\bash.exe",
        "C:\\cygwin\\bin\\bash.exe",
    ]
    return candidates


def _pwsh_candidates(environ: Mapping[str, str], os_kind: HostOs) -> list[str]:
    if os_kind is HostOs.WINDOWS:
        candidates = _path_candidates(environ.get("PATH", ""), "pwsh.exe", True)
        for env_name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            root = environ.get(env_name)
            if root:
                candidates.append(_join_windows(root, "PowerShell", "7", "pwsh.exe"))
        return candidates
    return _path_candidates(environ.get("PATH", ""), "pwsh", False)


def _absolute(candidate: str) -> str | None:
    if os.path.isabs(candidate):
        return os.path.normpath(candidate)
    return os.path.abspath(candidate)


def _probe(executable: str, args: tuple[str, ...]) -> bool:
    if not os.path.exists(executable):
        return False
    try:
        proc = subprocess.run(
            [executable, *args],
            capture_output=True,
            timeout=PROBE_TIMEOUT_SECONDS,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def find_bash(environ: Mapping[str, str], os_kind: HostOs) -> Executable | None:
    """探测 Bash 或主机 POSIX shell；iOS/未知平台返回 None。"""
    if os_kind in (HostOs.IOS, HostOs.OTHER):
        return None
    if os_kind is HostOs.WINDOWS:
        for candidate in _windows_bash_candidates(environ):
            absolute = _absolute(candidate)
            if absolute and _probe(absolute, _WINDOWS_BASH_ARGS):
                return Executable(absolute, Interpreter.BASH)
        return None
    for candidate in _posix_bash_candidates(environ.get("PATH", ""), os_kind):
        absolute = _absolute(candidate)
        if absolute and _probe(absolute, _BASH_ARGS):
            interpreter = Interpreter.POSIX if os.path.basename(candidate) == "sh" else Interpreter.BASH
            return Executable(absolute, interpreter)
    return None


def find_pwsh(environ: Mapping[str, str], os_kind: HostOs) -> Executable | None:
    """单独探测 PowerShell 7；iOS/未知平台返回 None。"""
    if os_kind in (HostOs.IOS, HostOs.OTHER):
        return None
    for candidate in _pwsh_candidates(environ, os_kind):
        absolute = _absolute(candidate)
        if absolute and _probe(absolute, _POWERSHELL_7_ARGS):
            return Executable(absolute, Interpreter.POWERSHELL)
    return None
