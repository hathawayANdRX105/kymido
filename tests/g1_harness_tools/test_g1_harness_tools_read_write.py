"""read / write 工具：文件版本、行范围分页、原子写入与错误消息。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from g0_core.harness_types.tool_contract import Call, Env
from g1_harness_tools.read import file_version, line_range, stream
from g1_harness_tools.read.line_range import RangeError, Selection
from g1_harness_tools.read.read import ReadTool
from g1_harness_tools.write.line_edit import replace as line_replace
from g1_harness_tools.write.write import WriteTool
from g1_prompt import registry as prompt_registry

# 测试是消费端：与 builder 一样把注入的提示目录交给工具。
read_tool = ReadTool(prompts=prompt_registry)
write_tool = WriteTool(prompts=prompt_registry)


def call_read(env: Env, arguments: str, call_id: str = "c"):
    return read_tool.invoke(Call(call_id, "read", arguments), env)


def call_write(env: Env, arguments: str, call_id: str = "c"):
    return write_tool.invoke(Call(call_id, "write", arguments), env)


def test_read_full_file(tmp_path: Path) -> None:
    """read 返回 file_hash、行范围与带行号的全文。"""
    (tmp_path / "a.txt").write_text("hello\nworld\n", encoding="utf-8")
    res = call_read(Env(str(tmp_path)), '{"path":"a.txt"}')
    assert not res.failed
    expected = f"file_hash: {file_version.hash_text('hello\nworld\n')}\nlines: 1-2/2\n1: hello\n2: world\n"
    assert res.output == expected


def test_read_missing_and_escape(tmp_path: Path) -> None:
    """缺失文件与越出 cwd 的路径都返回 failed 与固定消息。"""
    env = Env(str(tmp_path))
    missing = call_read(env, '{"path":"nope.txt"}')
    assert missing.failed and "no such file" in missing.output
    escape = call_read(env, '{"path":"../../etc/passwd"}')
    assert escape.failed and "path is outside the session cwd" in escape.output


def test_read_range_paging_preserves_crlf_and_hash(tmp_path: Path) -> None:
    """范围读取保留原始行号与 CRLF，hash 始终针对全文。"""
    contents = "甲\r\n乙\r\n丙"
    (tmp_path / "text.txt").write_text(contents, encoding="utf-8")
    env = Env(str(tmp_path))
    digest = file_version.hash_text(contents)
    for arguments, body in (
        ('{"path":"text.txt","offset":2}', "lines: 2-2/3\n2: 乙\n"),
        ('{"path":"text.txt","offset":2,"limit":100}', "lines: 2-3/3\n2: 乙\n3: 丙\n"),
    ):
        res = call_read(env, arguments)
        assert not res.failed
        assert res.output == f"file_hash: {digest}\n{body}"


def test_read_empty_and_invalid_ranges(tmp_path: Path) -> None:
    """空文件可读；非法 offset/limit 组合被拒绝。"""
    (tmp_path / "empty.txt").write_text("", encoding="utf-8")
    env = Env(str(tmp_path))
    empty = call_read(env, '{"path":"empty.txt"}')
    assert not empty.failed and empty.output.endswith("lines: 0-0/0\n")
    for arguments in (
        '{"path":"empty.txt","limit":2}',
        '{"path":"empty.txt","offset":0}',
        '{"path":"empty.txt","offset":1}',
        '{"path":"empty.txt","offset":1,"limit":0}',
        '{"path":"empty.txt","offset":"1"}',
    ):
        assert call_read(env, arguments).failed


def test_legacy_range_arguments_rejected(tmp_path: Path) -> None:
    """旧参数名 start_line/line_count 报普通 InvalidRange 错误，write 不会静默变成整文件覆盖。"""
    target = tmp_path / "text.txt"
    target.write_text("a\nb\nc\n", encoding="utf-8")
    env = Env(str(tmp_path))
    digest = file_version.hash_text("a\nb\nc\n")
    read_old = call_read(env, '{"path":"text.txt","start_line":2,"line_count":1}')
    assert read_old.failed and read_old.output.startswith("invalid range:")
    write_old = call_write(
        env,
        f'{{"path":"text.txt","content":"X\\n","start_line":2,"line_count":1,"expected_hash":"{digest}"}}',
    )
    assert write_old.failed and write_old.output.startswith("invalid range:")
    assert target.read_text(encoding="utf-8") == "a\nb\nc\n"


def test_read_oversized_line_errors(tmp_path: Path) -> None:
    """单行超过 256 KiB 响应上限时返回 OutputTooLarge 消息。"""
    (tmp_path / "large.txt").write_text("x" * (stream.MAX_OUTPUT_BYTES + 1), encoding="utf-8")
    res = call_read(Env(str(tmp_path)), '{"path":"large.txt"}')
    assert res.failed
    assert res.output == "a requested line is too large to fit within the 256 KiB read response. Choose another range."


def test_read_large_file_index_and_reuse(tmp_path: Path) -> None:
    """大文件首读建立检查点索引，后续范围读取复用；文件变化后 hash 更新。"""
    contents = "".join("\n" if index % 16 == 15 else "a" for index in range(stream.SMALL_FILE_LIMIT + 128))
    (tmp_path / "large.txt").write_text(contents, encoding="utf-8")
    env = Env(str(tmp_path))
    first = call_read(env, '{"path":"large.txt"}')
    assert not first.failed and "next_offset:" in first.output

    ranged = call_read(env, '{"path":"large.txt","offset":120000,"limit":2}')
    assert not ranged.failed
    assert ranged.output.startswith("file_hash: ")
    assert "120000: " in ranged.output

    changed = "b" + contents[1:]
    (tmp_path / "large.txt").write_text(changed, encoding="utf-8")
    refreshed = call_read(env, '{"path":"large.txt","offset":120000,"limit":1}')
    assert not refreshed.failed
    assert refreshed.output.startswith(f"file_hash: {file_version.hash_text(changed)}\n")


def test_read_rejects_directory_and_oversized_file(tmp_path: Path) -> None:
    """目录与非普通文件、超过 512 MiB 的稀疏文件被拒绝。"""
    (tmp_path / "directory").mkdir()
    env = Env(str(tmp_path))
    directory = call_read(env, '{"path":"directory"}')
    assert directory.failed and directory.output == "path is not a regular file"

    oversized = tmp_path / "oversized.txt"
    with open(oversized, "wb") as handle:
        handle.truncate(file_version.MAX_FILE_BYTES + 1)
    res = call_read(env, '{"path":"oversized.txt","offset":1}')
    assert res.failed and res.output == "file or generated content exceeds 512 MiB"


def test_write_creates_parent_dirs_and_rejects_escape(tmp_path: Path) -> None:
    """write 创建缺失父目录并返回字节数与 hash；越界路径拒绝。"""
    env = Env(str(tmp_path))
    res = call_write(env, '{"path":"sub/dir/b.txt","content":"hi"}')
    assert not res.failed
    assert res.output == f"wrote 2 bytes to sub/dir/b.txt\nfile_hash: {file_version.hash_text('hi')}"
    assert (tmp_path / "sub/dir/b.txt").read_text(encoding="utf-8") == "hi"
    escape = call_write(env, '{"path":"../x.txt","content":"no"}')
    assert escape.failed and escape.output == "path is outside the session cwd"


def test_write_hash_roundtrip_and_range_edit(tmp_path: Path) -> None:
    """read 的 hash 支持行块改写与全文覆盖，新 hash 可连续使用，附近换行风格保留。"""
    (tmp_path / "text.txt").write_bytes(b"before\r\nold\r\nafter\r\n")
    env = Env(str(tmp_path))
    issued = call_read(env, '{"path":"text.txt","offset":2}')
    assert not issued.failed
    initial_hash = issued.output[len("file_hash: ") :][:64]

    changed = call_write(
        env,
        f'{{"path":"text.txt","content":"甲\\n乙\\n","offset":2,"expected_hash":"{initial_hash}"}}',
    )
    assert not changed.failed
    assert (tmp_path / "text.txt").read_bytes() == "before\r\n甲\r\n乙\r\nafter\r\n".encode()
    offset = changed.output.index("file_hash: ") + len("file_hash: ")
    new_hash = changed.output[offset : offset + 64]

    overwritten = call_write(env, f'{{"path":"text.txt","content":"verbatim\\nfinal","expected_hash":"{new_hash}"}}')
    assert not overwritten.failed
    assert (tmp_path / "text.txt").read_text(encoding="utf-8") == "verbatim\nfinal"


def test_write_rejects_bad_hash_and_range_keeps_file(tmp_path: Path) -> None:
    """缺失/过期/非法 hash 或非法范围时原文保持不变。"""
    before = "before\nkeep\n"
    (tmp_path / "text.txt").write_text(before, encoding="utf-8")
    digest = file_version.hash_text(before)
    env = Env(str(tmp_path))
    requests = [
        '{"path":"text.txt","content":"lost"}',
        f'{{"path":"text.txt","content":"lost","expected_hash":"{file_version.hash_text("stale")}"}}',
        '{"path":"text.txt","content":"lost","expected_hash":"bad"}',
        '{"path":"text.txt","content":"lost","expected_hash":"' + "z" * 64 + '"}',
        f'{{"path":"text.txt","content":"lost","offset":2,"limit":2,"expected_hash":"{digest}"}}',
        f'{{"path":"text.txt","content":"lost","offset":0,"expected_hash":"{digest}"}}',
        f'{{"path":"text.txt","content":"lost","limit":1,"expected_hash":"{digest}"}}',
        f'{{"path":"text.txt","content":"lost","offset":1,"limit":-1,"expected_hash":"{digest}"}}',
    ]
    for arguments in requests:
        res = call_write(env, arguments)
        assert res.failed
        assert (tmp_path / "text.txt").read_text(encoding="utf-8") == before


def test_write_insert_delete_and_eof_newline_semantics(tmp_path: Path) -> None:
    """插入（limit=0）与删除保持行语义与 EOF 换行状态。"""
    target = tmp_path / "text.txt"
    target.write_text("a\nb", encoding="utf-8")
    env = Env(str(tmp_path))
    inserted = call_write(
        env,
        '{"path":"text.txt","content":"c\\n","offset":3,"limit":0,"expected_hash":"' + file_version.hash_text("a\nb") + '"}',
    )
    assert not inserted.failed
    assert target.read_text(encoding="utf-8") == "a\nb\nc"

    current = target.read_text(encoding="utf-8")
    deleted = call_write(
        env,
        '{"path":"text.txt","content":"","offset":2,"limit":1,"expected_hash":"' + file_version.hash_text(current) + '"}',
    )
    assert not deleted.failed
    assert target.read_text(encoding="utf-8") == "a\nc"


def test_line_edit_cases() -> None:
    """小文件范围改写覆盖插入、删除、CRLF、无末尾换行等 11 组用例。"""
    cases = [
        ("a\nb\nc\n", 2, 1, "甲\n乙\n", "a\n甲\n乙\nc\n"),
        ("a\r\nb\r\nc\n", 2, 1, "甲\n乙", "a\r\n甲\r\n乙\r\nc\n"),
        ("a\nb\nc", 3, 1, "", "a\nb"),
        ("a\r\nb", 2, 1, "", "a"),
        ("a\nb\n", 2, 1, "", "a\n"),
        ("a\nb", 3, 0, "c\n", "a\nb\nc"),
        ("a\nb\n", 3, 0, "c", "a\nb\nc\n"),
        ("a\nb\n", 1, 0, "\n", "\na\nb\n"),
        ("a\nb", 2, 0, "", "a\nb"),
        ("a\nb", 1, 2, "", ""),
        ("", 1, 0, "甲\r\n乙\r\n", "甲\n乙"),
    ]
    for before, start, count, replacement, after in cases:
        assert line_replace(before, line_range.Range(start, count), replacement) == after


def test_line_range_counts() -> None:
    """物理行计数、范围选择与越界判定。"""
    assert line_range.count("") == 0
    assert line_range.count("甲\r\n乙\r\n") == 2
    assert line_range.count("甲\n乙") == 2
    assert line_range.count("\n") == 1
    assert line_range.selected_count(line_range.Range(2, 10**18), 2, Selection.READ) == 1
    assert line_range.selected_count(line_range.Range(3, 0), 2, Selection.WRITE) == 0
    with pytest.raises(RangeError):
        line_range.selected_count(line_range.Range(2, 2), 2, Selection.WRITE)
    span = line_range.select("甲\r\n乙\r\n丙", line_range.Range(2, 1), Selection.WRITE)
    assert "甲\r\n乙\r\n丙"[span.start : span.end] == "乙\r\n"
    tail = line_range.select("甲\n乙", line_range.Range(2, 10**18), Selection.READ)
    assert tail.limit == 1
    with pytest.raises(RangeError):
        line_range.select("甲\n乙", line_range.Range(2, 2), Selection.WRITE)
    with pytest.raises(RangeError):
        line_range.select("", line_range.Range(1, 1), Selection.READ)


def test_write_force_streaming_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """把阈值降到 0，让小文件也走流式 transform，验证两条路径结果一致。"""
    target = tmp_path / "big.txt"
    original = "l1\r\nl2\r\nl3\r\nl4"
    target.write_bytes(original.encode())
    env = Env(str(tmp_path))
    digest = file_version.hash_text(original)
    from g1_harness_tools.write import write as write_module

    monkeypatch.setattr(write_module, "STREAM_THRESHOLD", 0)
    res = call_write(
        env,
        '{"path":"big.txt","content":"X\\nY\\nZ","offset":2,"limit":2,"expected_hash":"' + digest + '"}',
    )
    assert not res.failed, res.output
    assert target.read_bytes() == b"l1\r\nX\r\nY\r\nZ\r\nl4"


def test_write_symlink_and_non_regular_refused(tmp_path: Path) -> None:
    """目标为符号链接或目录时 write 拒绝写入。"""
    env = Env(str(tmp_path))
    if hasattr(os, "symlink"):
        (tmp_path / "real.txt").write_text("real", encoding="utf-8")
        os.symlink(tmp_path / "real.txt", tmp_path / "link.txt")
        res = call_write(env, '{"path":"link.txt","content":"x"}')
        assert res.failed and "symbolic link" in res.output
    (tmp_path / "dir").mkdir()
    res = call_write(env, '{"path":"dir","content":"x"}')
    assert res.failed and res.output == "path is not a regular file"
