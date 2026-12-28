"""bash 工具：使用探测到的 Bash 或 POSIX shell 执行命令。"""

from __future__ import annotations

from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Kind,
    Parameters,
    Property,
    Result,
    Risk,
)

from ..common.args import arg_string
from ..common.results import make_result
from .execute import Executable, HostOs, Interpreter, run_process

DESCRIPTION = (
    "Run terminal commands for builds, tests, package operations and other command-line work in the session working directory. "
    "Required command contains the complete script. Example, one call per line:\n```json\n{\"command\":\"printf '%s\\n' hello\"}\n```\n" 
    "Quote paths with spaces and use commands installed on the execution host. Each call starts a fresh process, so directory changes and variables do not persist between calls. "
    "Commands may read or modify paths outside the working directory. Calls time out after 3 minutes by default, "
    "and pass `timeout` in milliseconds to change it up to 10 minutes. Each output stream is limited to 32 KiB. "
    "A nonzero exit code marks the result failed, and stderr is returned separately in the output."
)

PARAMETERS = Parameters(
    properties=(
        Property("command", Kind.STRING, "Shell command line."),
        Property(
            "timeout",
            Kind.INTEGER,
            "Optional timeout in milliseconds before the command is stopped, defaults to 180000 for 3 minutes, "
            "maximum 600000 for 10 minutes. Raise it for long builds or test runs.",
        ),
    ),
    required=("command",),
)

_LANGUAGE_BASH = "Use Bash syntax."
_LANGUAGE_POSIX = "Use POSIX sh syntax. Bash-specific features are unavailable."

_PLATFORM_HINTS = {
    HostOs.LINUX: "The execution host is Linux. Use Linux paths and commands installed on this host.",
    HostOs.MACOS: "The execution host is macOS. System utilities may use BSD options, so check supported flags before using GNU-specific options.",
    HostOs.WINDOWS: "The execution host is Windows with a Git for Windows, MSYS2 or Cygwin shell. Use that shell's path conventions and quote Windows paths containing spaces.",
    HostOs.ANDROID: "The execution host is Android. Available commands and writable paths depend on the app environment, so do not assume desktop utilities are installed.",
    HostOs.IOS: "The execution host is iOS. Local execution requires an explicitly supplied shell.",
    HostOs.OTHER: "Use the execution host's installed commands and path conventions.",
}


def describe_bash(os_kind: HostOs, posix: bool) -> str:
    """拼接当前主机和实际 shell 的使用提示。"""
    language = _LANGUAGE_POSIX if posix else _LANGUAGE_BASH
    return f"{DESCRIPTION} {language} {_PLATFORM_HINTS[os_kind]}"


class BashTool:
    """bash 工具实现：用探测到的 shell 在会话 cwd 执行命令。"""
    name = "bash"
    risk = Risk.WRITE
    parameters = PARAMETERS

    def __init__(self, shell: Executable) -> None:
        self.shell = shell
        self.description = DESCRIPTION

    def with_host(self, os_kind: HostOs) -> BashTool:
        """返回带当前主机描述的 BashTool 副本。"""
        described = BashTool(self.shell)
        described.description = describe_bash(os_kind, self.shell.interpreter is Interpreter.POSIX)
        return described

    def invoke(self, call: Call, env: Env) -> Result:
        """解析 command 参数并在会话 cwd 里执行。"""
        args = _parse(call)
        command = arg_string(args, "command")
        if command is None:
            return make_result(call, "invalid arguments", failed=True)
        return run_process([self.shell.executable, "-c", command], env, call)


def _parse(call: Call) -> dict[str, object]:
    import json

    try:
        value = json.loads(call.arguments)
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def tool_for(shell: Executable, os_kind: HostOs) -> BashTool:
    """按主机与解释器构造带正确描述的 BashTool。"""
    return BashTool(shell).with_host(os_kind)
