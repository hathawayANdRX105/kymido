"""shell 工具：bash/pwsh 执行、解释器探测、preset 与 ToolsetBuilder 装配。"""

from __future__ import annotations

from pathlib import Path

import pytest

from g0_core.harness_types.tool_contract import Call, Env, Risk
from g1_harness_tools.assembly.builder import BuildError, Diagnostic, build
from g1_harness_tools.assembly.platform_profile import PlatformProfile
from g1_harness_tools.assembly.preset import ToolName, UsagePreset
from g1_harness_tools.shell.bash import BashTool, describe_bash
from g1_harness_tools.shell.discovery import find_bash, find_pwsh
from g1_harness_tools.shell.execute import (
    DEFAULT_TIMEOUT_MS,
    MAX_TIMEOUT_MS,
    Executable,
    HostOs,
    Interpreter,
    _timeout_ms,
)
from g1_harness_tools.shell.pwsh import PwshTool, command_args


def test_preset_tool_sets() -> None:
    """四个用途预设各自声明完整工具集合，parse 只认稳定名字。"""
    assert UsagePreset.REVIEW.tools() == (ToolName.READ, ToolName.GREP)
    assert UsagePreset.CODING.tools() == (ToolName.READ, ToolName.WRITE, ToolName.GREP, ToolName.BASH)
    assert UsagePreset.CODING_PWSH.tools() == (ToolName.READ, ToolName.WRITE, ToolName.GREP, ToolName.PWSH)
    assert UsagePreset.SANDBOX.tools() == (ToolName.READ, ToolName.WRITE, ToolName.GREP)
    assert UsagePreset.parse("coding-pwsh") is UsagePreset.CODING_PWSH
    assert UsagePreset.parse("sandbox") is UsagePreset.SANDBOX
    assert UsagePreset.parse("chat") is None


def test_preset_initial_by_host() -> None:
    """Windows 有 PowerShell 时选 coding-pwsh，其余选 coding。"""
    assert UsagePreset.initial(HostOs.WINDOWS, True) is UsagePreset.CODING_PWSH
    assert UsagePreset.initial(HostOs.WINDOWS, False) is UsagePreset.CODING
    assert UsagePreset.initial(HostOs.ANDROID, True) is UsagePreset.CODING
    assert UsagePreset.initial(HostOs.IOS, False) is UsagePreset.CODING


def test_describe_bash_includes_platform_and_language() -> None:
    """bash 描述拼接当前平台提示与 shell 语言提示（POSIX/Bash）。"""
    android_posix = describe_bash(HostOs.ANDROID, True)
    assert "Android" in android_posix and "Use POSIX sh syntax" in android_posix
    linux_bash = describe_bash(HostOs.LINUX, False)
    assert "Linux" in linux_bash and "Use Bash syntax." in linux_bash


def test_pwsh_command_args_keep_command_as_single_argument() -> None:
    """PowerShell 原始命令作为一个完整脚本参数，带严格错误偏好与退出码透传。"""
    argv = command_args("pwsh", "Write-Output 'hello world'")
    assert len(argv) == 6
    assert "Write-Output 'hello world'" in argv[5]
    assert argv[5].startswith("$ErrorActionPreference = 'Stop'\n")
    assert argv[5].endswith("if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }\n")


def test_find_bash_skips_ios_and_unknown() -> None:
    """iOS 与未知平台不探测任何 shell。"""
    assert find_bash({}, HostOs.IOS) is None
    assert find_pwsh({}, HostOs.IOS) is None
    assert find_bash({}, HostOs.OTHER) is None


def test_find_bash_returns_absolute_path() -> None:
    """探测到的 Bash 是可执行绝对路径。"""
    found = find_bash({}, HostOs.LINUX)
    if found is None:
        pytest.skip("no bash on host")
    assert found.executable.startswith("/")


@pytest.fixture
def bash_shell() -> Executable:
    found = find_bash({}, HostOs.LINUX) or find_bash({}, HostOs.ANDROID)
    if found is None:
        pytest.skip("no bash on host")
    return found


def test_bash_executes_and_reports_exit_and_stderr(bash_shell: Executable, tmp_path: Path) -> None:
    """bash 执行命令、非零退出码标 failed、stderr 单独成段。"""
    tool = BashTool(bash_shell)
    env = Env(str(tmp_path))
    ok = tool.invoke(Call("c1", "bash", '{"command":"echo hi"}'), env)
    assert not ok.failed and ok.output == "hi\n"
    bad = tool.invoke(Call("c2", "bash", '{"command":"echo oops >&2; exit 3"}'), env)
    assert bad.failed and bad.output == "exit 3\n\n[stderr]\noops\n"
    pwd = tool.invoke(Call("c3", "bash", '{"command":"pwd"}'), env)
    assert not pwd.failed and pwd.output.strip() == str(tmp_path)


def test_bash_output_limit_marks_failed(bash_shell: Executable, tmp_path: Path) -> None:
    """输出超过 32 KiB 上限时标 failed 并给 output exceeded。"""
    tool = BashTool(bash_shell)
    res = tool.invoke(
        Call("c1", "bash", '{"command":"head -c 40000 /dev/zero | tr \'\\\\0\' \'a\'"}'),
        Env(str(tmp_path)),
    )
    assert res.failed and "output exceeded" in res.output


def test_bash_missing_command_reports_failed(tmp_path: Path) -> None:
    """解释器不存在时返回 failed 结果而不是抛异常。"""
    tool = BashTool(Executable("/nonexistent/bash-xyz", Interpreter.BASH))
    res = tool.invoke(Call("c1", "bash", '{"command":"echo hi"}'), Env(str(tmp_path)))
    assert res.failed


def test_bash_timeout_override(bash_shell: Executable, tmp_path: Path) -> None:
    """timeout 参数（毫秒）覆盖默认超时，超时消息带毫秒值。"""
    tool = BashTool(bash_shell)
    res = tool.invoke(Call("c1", "bash", '{"command":"sleep 5","timeout":1000}'), Env(str(tmp_path)))
    assert res.failed and "timed out after 1000ms" in res.output


def test_timeout_override_bounds() -> None:
    """timeout 非正数、布尔或非整数回落默认，超过上限按上限。"""
    assert _timeout_ms(Call("c1", "bash", "{}")) == DEFAULT_TIMEOUT_MS
    assert _timeout_ms(Call("c1", "bash", '{"timeout":0}')) == DEFAULT_TIMEOUT_MS
    assert _timeout_ms(Call("c1", "bash", '{"timeout":-5}')) == DEFAULT_TIMEOUT_MS
    assert _timeout_ms(Call("c1", "bash", '{"timeout":true}')) == DEFAULT_TIMEOUT_MS
    assert _timeout_ms(Call("c1", "bash", '{"timeout":"1000"}')) == DEFAULT_TIMEOUT_MS
    assert _timeout_ms(Call("c1", "bash", '{"timeout":120000}')) == 120000
    assert _timeout_ms(Call("c1", "bash", '{"timeout":99999999}')) == MAX_TIMEOUT_MS


def test_pwsh_tool_requires_command(tmp_path: Path) -> None:
    """pwsh 缺少 command 参数时返回 failed。"""
    tool = PwshTool(Executable("pwsh", Interpreter.POWERSHELL))
    res = tool.invoke(Call("c1", "pwsh", "{}"), Env(str(tmp_path)))
    assert res.failed


def _profile(tmp_path: Path, **overrides: object) -> PlatformProfile:
    base = dict(
        os=HostOs.ANDROID,
        bash=Executable("/system/bin/sh", Interpreter.POSIX),
        pwsh=None,
        grep_available=True,
    )
    base.update(overrides)
    return PlatformProfile(**base)  # type: ignore[arg-type]


def test_builder_coding_tools(tmp_path: Path) -> None:
    """coding 预设装配 read/write/grep/bash，bash 描述带主机提示。"""
    built = build(_profile(tmp_path), UsagePreset.CODING)
    assert [tool.name for tool in built.tools] == ["read", "write", "grep", "bash"]
    bash = built.tools[-1]
    assert isinstance(bash, BashTool)
    assert "Android" in bash.description and "Use POSIX sh syntax" in bash.description


def test_builder_appends_extras_and_rejects_duplicates(tmp_path: Path) -> None:
    """追加扩展工具在预设之后；工具重名（含与预设重名）抛 DuplicateTool。"""
    class Extra:
        name = "extra"
        description = ""
        risk = Risk.READ
        parameters = None

        def invoke(self, call: Call, env: Env) -> object:  # type: ignore[override]
            raise NotImplementedError

    built = build(_profile(tmp_path), UsagePreset.REVIEW, extra_tools=(Extra(),))  # type: ignore[arg-type]
    assert [tool.name for tool in built.tools] == ["read", "grep", "extra"]

    with pytest.raises(BuildError) as exc:
        build(_profile(tmp_path), UsagePreset.REVIEW, extra_tools=(Extra(), Extra()))  # type: ignore[arg-type]
    assert exc.value.kind == "DuplicateTool"

    class DuplicateRead:
        name = "read"
        description = ""
        risk = Risk.READ
        parameters = None

    with pytest.raises(BuildError):
        build(_profile(tmp_path), UsagePreset.REVIEW, extra_tools=(DuplicateRead(),))  # type: ignore[arg-type]


def test_builder_grep_missing_diagnostic_and_shell_errors(tmp_path: Path) -> None:
    """grep 不可用时降级为诊断；缺 bash/pwsh 报对应错误，review 预设不依赖 shell。"""
    review = build(_profile(tmp_path, grep_available=False), UsagePreset.REVIEW)
    assert [tool.name for tool in review.tools] == ["read"]
    assert review.diagnostics == (Diagnostic.grep_unavailable(),)

    no_shell = _profile(tmp_path, bash=None, pwsh=None)
    with pytest.raises(BuildError) as exc:
        build(no_shell, UsagePreset.CODING)
    assert exc.value.kind == "BashUnavailable"
    assert len(build(no_shell, UsagePreset.REVIEW).tools) >= 1

    with pytest.raises(BuildError) as exc:
        build(_profile(tmp_path), UsagePreset.CODING_PWSH)
    assert exc.value.kind == "PowerShellUnavailable"


def test_builder_sandbox_needs_no_shell(tmp_path: Path) -> None:
    """sandbox 预设没有 shell：主机探不到任何解释器时仍能装配出 read/write/grep。"""
    no_shell = _profile(tmp_path, bash=None, pwsh=None)
    built = build(no_shell, UsagePreset.SANDBOX)
    assert [tool.name for tool in built.tools] == ["read", "write", "grep"]
    assert built.diagnostics == ()


def test_builder_windows_coding_pwsh_uses_profile_pwsh(tmp_path: Path) -> None:
    """Windows coding-pwsh 装配的 pwsh 使用 profile 里的路径。"""
    pwsh = Executable("C:\\Program Files\\PowerShell\\7\\pwsh.exe", Interpreter.POWERSHELL)
    profile = _profile(tmp_path, os=HostOs.WINDOWS, pwsh=pwsh)
    built = build(profile, UsagePreset.initial(profile.os, profile.pwsh is not None))
    assert [tool.name for tool in built.tools] == ["read", "write", "grep", "pwsh"]
    assert built.tools[-1].shell.executable == pwsh.executable  # type: ignore[attr-defined]
