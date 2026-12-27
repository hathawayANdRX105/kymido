"""每种用途完整声明工具集合，避免预设之间形成继承链。"""

from __future__ import annotations

from enum import Enum

from ..shell.execute import HostOs


class ToolName(Enum):
    """稳定工具名：read / write / grep / bash / pwsh。"""
    READ = "read"
    WRITE = "write"
    GREP = "grep"
    BASH = "bash"
    PWSH = "pwsh"

    def text(self) -> str:
        """工具名的稳定文本。"""
        return self.value


class UsagePreset(Enum):
    """用途预设：review / coding / coding-pwsh / sandbox，各自声明完整工具集合。"""
    REVIEW = "review"
    CODING = "coding"
    CODING_PWSH = "coding-pwsh"
    SANDBOX = "sandbox"

    def tools(self) -> tuple[ToolName, ...]:
        """每个预设独立给出完整工具集合，不依赖其他预设。"""
        if self is UsagePreset.REVIEW:
            return (ToolName.READ, ToolName.GREP)
        if self is UsagePreset.SANDBOX:
            # 文件类工具，没有 shell：Android 应用内不能 exec 系统解释器，见 apps/mobile/android.py。
            return (ToolName.READ, ToolName.WRITE, ToolName.GREP)
        if self is UsagePreset.CODING:
            return (ToolName.READ, ToolName.WRITE, ToolName.GREP, ToolName.BASH)
        return (ToolName.READ, ToolName.WRITE, ToolName.GREP, ToolName.PWSH)

    @classmethod
    def parse(cls, value: str) -> UsagePreset | None:
        """从配置文本解析预设名；未知值返回 None。"""
        for item in cls:
            if item.value == value:
                return item
        return None

    @classmethod
    def initial(cls, os_kind: HostOs, pwsh_available: bool) -> UsagePreset:
        """未显式配置时：Windows 发现 PowerShell 用 coding-pwsh，其余 coding。"""
        if os_kind is HostOs.WINDOWS and pwsh_available:
            return UsagePreset.CODING_PWSH
        return UsagePreset.CODING
