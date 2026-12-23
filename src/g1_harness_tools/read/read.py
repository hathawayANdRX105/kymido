"""read 输出文件版本与带原始行号的连续文本块。"""

from __future__ import annotations

import os

from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Kind,
    Parameters,
    Property,
    Result,
    Risk,
)

from ..paths import OutsideCwd, resolve_in_cwd
from ..results import make_result
from . import file_version, line_range, stream
from .file_version import FileError

TOOL_DESCRIPTION = (
    "Read a text file or selected lines. Use grep to find an unknown path or line, then read "
    "the surrounding text. Example: {\"path\":\"src/config.py\"} reads the whole file. "
    "{\"path\":\"src/config.py\",\"start_line\":24,\"line_count\":8} reads lines 24 through 31. "
    "Results include original line numbers and file_hash for write.expected_hash. If next_start_line "
    "appears, continue from it. For a bounded request, subtract returned lines from the requested "
    "count. To continue through EOF, use TOTAL-next_start_line+1 from the read result as line_count. "
    "Omit both range fields "
    "to read the whole file. With start_line set, line_count defaults to 1. A line_count requires "
    "start_line, and a count extending past EOF reads through EOF. Empty files are readable. If the file "
    "is binary, over 512 MiB, or has a line too large to return, use bash with a targeted command. "
    "If the file changes before an edit, read it again."
)

PARAMETERS = Parameters(
    properties=(
        Property(
            "path",
            Kind.STRING,
            "Required path relative to the session working directory. A path using .. to leave it is rejected. Reads follow symlinks.",
        ),
        Property(
            "start_line",
            Kind.INTEGER,
            "Optional first line, starting at 1. Omit it and line_count to read the whole file. A start beyond EOF fails.",
        ),
        Property(
            "line_count",
            Kind.INTEGER,
            "Optional positive count. Requires start_line and defaults to 1. A count extending past EOF reads through EOF.",
        ),
    ),
    required=("path",),
)


class ReadTool:
    """read 工具实现：输出文件版本（file_hash）与带行号的文本块。"""
    name = "read"
    description = TOOL_DESCRIPTION
    risk = Risk.READ
    parameters = PARAMETERS

    def invoke(self, call: Call, env: Env) -> Result:
        """执行 read：成功返回 file_hash + 分页正文，失败返回稳定错误文本。"""
        try:
            output = self._execute(call, env)
        except (FileError, line_range.RangeError, OutsideCwd, ValueError) as exc:
            return make_result(call, file_version.failure_message(exc), failed=True)
        return make_result(call, output, failed=False)

    def _execute(self, call: Call, env: Env) -> str:
        args = file_version.parse_call_arguments(call)
        path = args.get("path")
        if not isinstance(path, str) or not path:
            raise FileError("InvalidArguments", file_version.failure_message(FileError("InvalidArguments", "")))
        rng = line_range.parse(args)
        request = (
            stream.Request(start_line=rng.start_line, line_count=rng.line_count, allow_empty=False)
            if rng is not None
            else stream.Request()
        )
        resolved = resolve_in_cwd(env, path)

        try:
            path_stat = os.stat(resolved)
        except FileNotFoundError as exc:
            raise FileError("FileNotFound", file_version.failure_message(exc)) from exc
        except OSError as exc:
            raise FileError("Failed", file_version.failure_message(exc)) from exc
        if not _is_regular(path_stat):
            raise FileError("NotRegularFile", file_version.failure_message(FileError("NotRegularFile", "")))
        if path_stat.st_size > file_version.MAX_FILE_BYTES:
            raise FileError("FileTooLarge", file_version.failure_message(FileError("FileTooLarge", "")))

        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(resolved, os.O_RDONLY)
        except FileNotFoundError as exc:
            raise FileError("FileNotFound", file_version.failure_message(exc)) from exc
        try:
            before = os.fstat(fd)
            if not _is_regular(before):
                raise FileError("NotRegularFile", file_version.failure_message(FileError("NotRegularFile", "")))
            if before.st_size > file_version.MAX_FILE_BYTES:
                raise FileError("FileTooLarge", file_version.failure_message(FileError("FileTooLarge", "")))
            identity = file_version.Identity.of(before)
            if identity != file_version.Identity.of(path_stat):
                raise FileError("FileChanged", file_version.failure_message(FileError("FileChanged", "")))

            if before.st_size <= stream.SMALL_FILE_LIMIT:
                contents = _read_all(fd, before.st_size)
                after = os.fstat(fd)
                if file_version.Identity.of(after) != identity:
                    raise FileError("FileChanged", file_version.failure_message(FileError("FileChanged", "")))
                page = stream.render_buffer(contents, request)
            else:
                metadata = stream.lookup(resolved, identity)
                if metadata is not None:
                    page = stream.render_cached(fd, resolved, metadata, identity, before.st_size, request)
                else:
                    page = stream.scan_and_remember(fd, resolved, identity, before.st_size, request)
        finally:
            os.close(fd)

        first_line = 0 if page.returned_lines == 0 else request.start_line
        last_line = 0 if page.returned_lines == 0 else first_line + page.returned_lines - 1
        out: list[str] = [f"file_hash: {page.digest}\nlines: {first_line}-{last_line}/{page.total_lines}\n"]
        if page.next_start_line is not None:
            out.append(f"next_start_line: {page.next_start_line}\n")
        out.append(page.body)
        if sum(len(item.encode("utf-8")) for item in out) > stream.MAX_OUTPUT_BYTES:
            raise FileError("OutputTooLarge", file_version.failure_message(FileError("OutputTooLarge", "")))
        return "".join(out)


def _is_regular(st: os.stat_result) -> bool:
    import stat as stat_mod

    return stat_mod.S_ISREG(st.st_mode)


def _read_all(fd: int, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    offset = 0
    while remaining > 0:
        chunk = os.pread(fd, min(stream.CHUNK_BYTES, remaining), offset)
        if not chunk:
            break
        chunks.append(chunk)
        offset += len(chunk)
        remaining -= len(chunk)
    if offset != size:
        raise FileError("FileChanged", file_version.failure_message(FileError("FileChanged", "")))
    return b"".join(chunks)


tool = ReadTool()
