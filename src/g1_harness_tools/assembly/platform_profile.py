"""装配前探测执行主机的能力，避免将客户端平台当作工具运行平台。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

from ..shell.discovery import find_bash, find_pwsh
from ..shell.execute import Executable, HostOs, host_os


@dataclass(frozen=True, slots=True)
class PlatformProfile:
    """执行主机能力探测结果：OS、bash/pwsh 解释器与 grep 可用性。"""
    os: HostOs
    bash: Executable | None
    pwsh: Executable | None
    grep_available: bool

    @classmethod
    def detect(cls, environ: Mapping[str, str] | None = None) -> PlatformProfile:
        """按当前进程环境探测 shell 与搜索能力。"""
        env = os.environ if environ is None else environ
        kind = host_os()
        return cls(
            os=kind,
            bash=find_bash(env, kind),
            pwsh=find_pwsh(env, kind),
            grep_available=kind in (HostOs.LINUX, HostOs.MACOS, HostOs.WINDOWS, HostOs.ANDROID),
        )
