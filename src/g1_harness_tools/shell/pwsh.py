"""pwsh 工具：使用 PowerShell 7 执行命令，与 bash 共用进程限制。"""

from __future__ import annotations

import json

from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Kind,
    Parameters,
    Property,
    Result,
    Risk,
)

from g0_core.harness_types.prompt_contract import PromptCatalog
from ..common.args import arg_string
from ..common.results import make_result
from .execute import Executable, run_process


PARAMETERS = Parameters(
    properties=(
        Property("command", Kind.STRING, "PowerShell command line."),
        Property(
            "timeout",
            Kind.INTEGER,
            "Optional timeout in milliseconds before the command is stopped, defaults to 180000 for 3 minutes, "
            "maximum 600000 for 10 minutes. Raise it for long builds or test runs.",
        ),
    ),
    required=("command",),
)

SCRIPT_TEMPLATE = "$ErrorActionPreference = 'Stop'\n{command}\nif ($null -ne $LASTEXITCODE) {{ exit $LASTEXITCODE }}\n"


def command_args(executable: str, command: str) -> list[str]:
    """PowerShell 参数：原始命令作为一个完整脚本参数。"""
    script = SCRIPT_TEMPLATE.format(command=command)
    return [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]


class PwshTool:
    """pwsh 工具实现：用 PowerShell 7 在会话 cwd 执行命令。"""
    name = "pwsh"

    @property
    def description(self) -> str:
        """工具描述（构造注入的 catalog，prompts/tools/pwsh.md，取用时读、reload 生效）。"""
        return self._prompts.text("tools/pwsh")
    risk = Risk.WRITE
    parameters = PARAMETERS

    def __init__(self, shell: Executable, *, prompts: PromptCatalog) -> None:
        """`prompts` 是构造时注入的提示目录（消费端装配时传入，见 PromptCatalog）。"""
        self.shell = shell
        self._prompts = prompts

    def invoke(self, call: Call, env: Env) -> Result:
        """解析 command 参数并通过 PowerShell 在会话 cwd 里执行。"""
        try:
            args = json.loads(call.arguments)
        except (ValueError, TypeError):
            args = {}
        command = arg_string(args, "command") if isinstance(args, dict) else None
        if command is None:
            return make_result(call, "invalid arguments", failed=True)
        return run_process(command_args(self.shell.executable, command), env, call)
