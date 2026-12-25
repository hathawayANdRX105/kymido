"""按主机能力校验平铺用途预设，避免向模型提供当前主机无法执行的工具。"""

from __future__ import annotations

from dataclasses import dataclass

from g0_core.harness_types.tool_contract import Tool

from ..grep.grep import tool as grep_tool
from ..read.read import tool as read_tool
from ..write.write import tool as write_tool
from .platform_profile import PlatformProfile
from .preset import ToolName, UsagePreset
from ..shell.bash import BashTool
from ..shell.pwsh import PwshTool


class BuildError(Exception):
    """装配失败：BashUnavailable / PowerShellUnavailable / ToolUnavailable / DuplicateTool。"""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """装配工具集时的降级诊断（如 grep 不可用）。"""
    code: str
    message: str

    @classmethod
    def grep_unavailable(cls) -> Diagnostic:
        """grep 无法在该主机上使用时产生的降级诊断。"""
        return cls("grep_unavailable", "grep was omitted because this build does not include its native search library")


@dataclass(frozen=True, slots=True)
class Toolset:
    """装配好的工具集：主机能力、工具列表与诊断。"""
    profile: PlatformProfile
    tools: tuple[Tool, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


def build(profile: PlatformProfile, preset: UsagePreset, extra_tools: tuple[Tool, ...] = ()) -> Toolset:
    """按 preset 与主机能力装配工具集；缺少必需 shell 或工具重名时报错。"""
    tools: list[Tool] = []
    diagnostics: list[Diagnostic] = []

    for name in preset.tools():
        if name is ToolName.GREP:
            if not profile.grep_available:
                diagnostics.append(Diagnostic.grep_unavailable())
                continue
            tools.append(grep_tool)
        elif name is ToolName.READ:
            tools.append(read_tool)
        elif name is ToolName.WRITE:
            tools.append(write_tool)
        elif name is ToolName.BASH:
            if profile.bash is None:
                raise BuildError("BashUnavailable")
            tools.append(BashTool(profile.bash).with_host(profile.os))
        elif name is ToolName.PWSH:
            if profile.pwsh is None:
                raise BuildError("PowerShellUnavailable")
            tools.append(PwshTool(profile.pwsh))

    for tool in extra_tools:
        tools.append(tool)

    seen: set[str] = set()
    for tool in tools:
        if tool.name in seen:
            raise BuildError("DuplicateTool")
        seen.add(tool.name)

    return Toolset(profile=profile, tools=tuple(tools), diagnostics=tuple(diagnostics))
