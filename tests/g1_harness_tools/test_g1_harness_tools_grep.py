"""grep 工具：快路径（rg 子进程）与纯 Python 回退路径必须产出相同结果。"""

from __future__ import annotations

from pathlib import Path

import pytest

from g0_core.harness_types.tool_contract import Call, Env
from g1_harness_tools.grep.grep import (
    MAX_MATCHES_PER_FILE,
    GrepTool,
    rg_executable,
)
from g1_prompt import registry as prompt_registry

# 测试是消费端：与 builder 一样把注入的提示目录交给工具。
tool = GrepTool(prompts=prompt_registry)


def invoke(env: Env, arguments: str, call_id: str = "c1"):
    return tool.invoke(Call(call_id, "grep", arguments), env)


def write(root: Path, rel: str, content: str) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


@pytest.fixture
def has_rg() -> bool:
    return rg_executable() is not None


def test_path_and_glob_scope_default_case_insensitive(tmp_path: Path) -> None:
    """path 与 glob 限定搜索范围，默认大小写不敏感。"""
    write(tmp_path, "src/a.py", "Needle here\n")
    write(tmp_path, "src/b.txt", "needle elsewhere\n")
    write(tmp_path, "outside.py", "needle outside path\n")
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":"src","glob":"*.py"}')
    assert not res.failed
    assert res.output == "src/a.py:1: Needle here\n"


def test_case_insensitive_can_be_disabled(tmp_path: Path) -> None:
    """case_insensitive=false 时大小写精确匹配。"""
    write(tmp_path, "a.py", "Needle\nneedle\n")
    res = invoke(Env(str(tmp_path)), '{"pattern":"NEEDLE","path":".","glob":"*.py","case_insensitive":false}')
    assert not res.failed and res.output == "no matches"


def test_fixed_strings_and_context(tmp_path: Path) -> None:
    """fixed_strings 按字面量匹配，context=1 输出前后各一行。"""
    write(tmp_path, "a.py", "before\na.b\nafter\naxb\n")
    res = invoke(Env(str(tmp_path)), '{"pattern":"a.b","path":".","glob":"*.py","fixed_strings":true,"context":1}')
    assert not res.failed
    assert res.output == "a.py-1- before\na.py:2: a.b\na.py-3- after\n"


def test_include_hidden_and_ignored(tmp_path: Path) -> None:
    """include_hidden_and_ignored 同时纳入隐藏路径与被 .gitignore 忽略的文件。"""
    write(tmp_path, ".gitignore", "ignored/\n")
    write(tmp_path, "visible.py", "needle visible\n")
    write(tmp_path, "ignored/hidden.py", "needle ignored\n")
    write(tmp_path, ".hidden/hidden.py", "needle hidden\n")
    ordinary = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"*.py"}')
    assert ordinary.output == "visible.py:1: needle visible\n"
    expanded = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"*.py","include_hidden_and_ignored":true}')
    assert ".hidden/hidden.py:1: needle hidden\n" in expanded.output
    assert "ignored/hidden.py:1: needle ignored\n" in expanded.output
    assert "visible.py:1: needle visible\n" in expanded.output


def test_glob_exclusion_and_ignore_both_apply(tmp_path: Path) -> None:
    """glob 的 ! 排除与 .gitignore 同时生效。"""
    write(tmp_path, ".gitignore", "ignored.py\n")
    write(tmp_path, "ignored.py", "needle ignored\n")
    write(tmp_path, "a.py", "needle a\n")
    write(tmp_path, "b.py", "needle b\n")
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"!a.py"}')
    assert res.output == "b.py:1: needle b\n"


def test_reads_latest_files_and_skips_oversized(tmp_path: Path) -> None:
    """每次调用读最新文件内容；超过 1 MiB 的文件跳过。"""
    write(tmp_path, "a.txt", "ordinary\n")
    before = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"*.txt"}')
    assert before.output == "no matches"
    write(tmp_path, "a.txt", "needle\n")
    after = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"*.txt"}')
    assert after.output == "a.txt:1: needle\n"
    write(tmp_path, "large.txt", "needle\n" + "x" * (1024 * 1024))
    oversized = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"large.txt"}')
    assert oversized.output == "no matches"


def test_global_quota_truncates_in_order(tmp_path: Path) -> None:
    """全局 200 条配额截断时保留有序前缀并追加截断提示。"""
    body = "needle\n" * MAX_MATCHES_PER_FILE
    for index in range(11):
        write(tmp_path, f"f{index:02d}.txt", body)
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"*.txt"}')
    lines = res.output.splitlines()
    for index in range(200):
        assert lines[index] == f"f{index // MAX_MATCHES_PER_FILE:02d}.txt:{index % MAX_MATCHES_PER_FILE + 1}: needle"
    assert "f10.txt:" not in res.output
    assert "[truncated: more matches exist]" in res.output


@pytest.mark.parametrize("use_rg", ["1", "0"])
def test_limit_caps_returned_matches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_rg: str) -> None:
    """limit 限制返回的输出行数并标记截断；快路径与回退路径一致。"""
    monkeypatch.setenv("KYMIDO_GREP_USE_RG", use_rg)
    write(tmp_path, "lines.txt", "needle\nneedle\nneedle\nneedle\n")
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"*.txt","limit":2}')
    assert not res.failed
    lines = res.output.splitlines()
    assert lines[:2] == ["lines.txt:1: needle", "lines.txt:2: needle"]
    assert "lines.txt:3:" not in res.output
    assert "[truncated: more matches exist]" in res.output


def test_limit_bounds_and_context_counting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """limit 非正数回落默认、超上限按上限；上下文行也计入输出配额。"""
    monkeypatch.setenv("KYMIDO_GREP_USE_RG", "0")
    env = Env(str(tmp_path))
    write(tmp_path, "lines.txt", "needle\nneedle\nneedle\nneedle\n")
    zero = invoke(env, '{"pattern":"needle","path":".","glob":"*.txt","limit":0}')
    assert not zero.failed and zero.output == "lines.txt:1: needle\nlines.txt:2: needle\nlines.txt:3: needle\nlines.txt:4: needle\n"
    negative = invoke(env, '{"pattern":"needle","path":".","glob":"*.txt","limit":-1}')
    assert negative.output == zero.output

    # 超过上限 200：按 200 输出并标记截断。
    body = "needle\n" * MAX_MATCHES_PER_FILE
    for index in range(11):
        write(tmp_path, f"cap{index:02d}.txt", body)
    capped = invoke(env, '{"pattern":"needle","path":".","glob":"cap*.txt","limit":9999}')
    matched = [line for line in capped.output.splitlines() if line.startswith("cap")]
    assert len(matched) == 200
    assert "[truncated: more matches exist]" in capped.output

    # 上下文行同样消耗配额：limit=3 时两行上下文 + 一个匹配就停。
    write(tmp_path, "ctx.txt", "before\nneedle\nmid\nneedle\nafter\n")
    ctx = invoke(env, '{"pattern":"needle","path":".","glob":"ctx.txt","context":1,"limit":3}')
    assert not ctx.failed
    assert ctx.output.splitlines()[:3] == [
        "ctx.txt-1- before",
        "ctx.txt:2: needle",
        "ctx.txt-3- mid",
    ]
    assert "[truncated: more matches exist]" in ctx.output


def test_rejects_invalid_regex_and_outside_cwd(tmp_path: Path) -> None:
    """非法正则（两种引擎都不接受）与 cwd 越界都显式失败，越界消息固定。"""
    res = invoke(Env(str(tmp_path)), '{"pattern":"(","path":".","glob":"**/*"}')
    assert res.failed
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":"../outside","glob":"**/*"}')
    assert res.failed and res.output == "path is outside the session cwd"


def test_rejects_empty_path_and_broad_glob(tmp_path: Path) -> None:
    """空 path 与超过一个 ** 的 glob 被拒绝。"""
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":"","glob":"*.py"}')
    assert res.failed
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"**/**/**/**/**"}')
    assert res.failed and "one" in res.output


def test_missing_path_reports_no_such_path(tmp_path: Path) -> None:
    """不存在的路径返回 failed + no such path。"""
    res = invoke(Env(str(tmp_path)), '{"pattern":"x","path":"nope","glob":"*"}')
    assert res.failed and res.output == "no such path"


def test_single_file_search(tmp_path: Path) -> None:
    """path 指向单个文件时只搜该文件。"""
    write(tmp_path, "dir/one.py", "alpha\nbeta alpha\n")
    res = invoke(Env(str(tmp_path)), '{"pattern":"alpha","path":"dir/one.py","glob":"*.py"}')
    assert not res.failed
    assert res.output == "dir/one.py:1: alpha\ndir/one.py:2: beta alpha\n"


@pytest.mark.parametrize("use_rg", ["1", "0"])
def test_fallback_and_fast_path_agree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_rg: str) -> None:
    """rg 快路径与纯 Python 回退路径在同一输入下输出一致。"""
    write(tmp_path, "src/a.py", "before\nneedle one\nafter\n")
    write(tmp_path, "src/b.py", "nothing\n")
    write(tmp_path, "src/c.txt", "needle text\n")
    write(tmp_path, ".gitignore", "skip.py\n")
    write(tmp_path, "src/skip.py", "needle skipped\n")
    monkeypatch.setenv("KYMIDO_GREP_USE_RG", use_rg)
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":"src","glob":"*.py","context":1}')
    assert not res.failed
    assert res.output == "src/a.py-1- before\nsrc/a.py:2: needle one\nsrc/a.py-3- after\n"


def test_rg_disabled_by_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """KYMIDO_GREP_USE_RG=0 时强制回退纯 Python 路径。"""
    monkeypatch.setenv("KYMIDO_GREP_USE_RG", "0")
    assert rg_executable() is None
    write(tmp_path, "a.py", "needle\n")
    res = invoke(Env(str(tmp_path)), '{"pattern":"needle","path":".","glob":"*.py"}')
    assert res.output == "a.py:1: needle\n"
