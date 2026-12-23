"""write 用文件 hash 校验全文或行块改写，再通过原子文件发布完整结果。"""

from __future__ import annotations

import os
import threading

from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Kind,
    Parameters,
    Property,
    Result,
    Risk,
)

from ..read import file_version, line_range, stream as read_stream
from ..read.line_range import RangeError
from ..paths import OutsideCwd, resolve_in_cwd
from ..results import make_result
from . import line_edit, stream as write_stream
from .stream import Plan

TOOL_DESCRIPTION = (
    "Create a text file, replace the whole file, or edit a range of lines. Example: "
    "{\"path\":\"note.txt\",\"content\":\"hello\\n\"} creates a file and missing parent directories. "
    "For an existing file, read it first and pass its file_hash as expected_hash. Omit both range "
    "fields to replace the whole file. "
    "{\"path\":\"note.txt\",\"start_line\":2,\"line_count\":2,\"content\":\"first\\nsecond\\nthird\",\"expected_hash\":\"<file_hash>\"} "
    "replaces two lines with three. Set line_count to 0 to insert before start_line. To append, use "
    "the total line count from read plus 1 as start_line and set line_count to 0. Copy content without "
    "read's line-number prefixes. Empty content deletes the selected lines or empties the whole file "
    "when no range is given. Range edits keep nearby line endings and the file's final newline state. "
    "Writes are atomic, and success returns a file_hash for the next edit. If the hash or range is stale, "
    "read again and retry. Files and content must be UTF-8 text without NUL bytes and stay within "
    "512 MiB. New-file writes fail if the destination exists. A symlink at the destination is refused, "
    "while parent-directory symlinks are followed. Use bash with a targeted command for binary files "
    "or data over the limit."
)

PARAMETERS = Parameters(
    properties=(
        Property("path", Kind.STRING, "Required path relative to the session working directory. A path using .. to leave it is rejected."),
        Property(
            "content",
            Kind.STRING,
            "Required replacement text. Without range fields, replaces the whole file. In range mode, replaces the selected lines and may contain any number of lines. Empty text deletes the selected range.",
        ),
        Property(
            "start_line",
            Kind.INTEGER,
            "Optional first line, starting at 1. Requires an existing file. Omit it and line_count to replace the whole file.",
        ),
        Property(
            "line_count",
            Kind.INTEGER,
            "Optional nonnegative count. Requires start_line and defaults to 1. Zero inserts before start_line. For append, use total_lines+1 from read with zero. The range must fit in the file.",
        ),
        Property(
            "expected_hash",
            Kind.STRING,
            "Required for an existing file. Use the 64-character file_hash from read or the last successful write. Omit when creating a new file.",
        ),
    ),
    required=("path", "content"),
)

_write_lock = threading.RLock()

STREAM_THRESHOLD = 4 * 1024 * 1024


class WriteTool:
    """write 工具实现：hash 校验的全文/行块替换 + 原子落盘。"""
    name = "write"
    description = TOOL_DESCRIPTION
    risk = Risk.WRITE
    parameters = PARAMETERS

    def invoke(self, call: Call, env: Env) -> Result:
        """执行 write 并把参数/文件/边界错误转成 failed 结果。"""
        try:
            output = self._execute(call, env)
        except (file_version.FileError, RangeError, OutsideCwd, ValueError, OSError) as exc:
            return make_result(call, file_version.failure_message(exc), failed=True)
        return make_result(call, output, failed=False)

    def _execute(self, call: Call, env: Env) -> str:
        args = file_version.parse_call_arguments(call)
        path = args.get("path")
        content = args.get("content")
        if not isinstance(path, str) or not path or not isinstance(content, str):
            raise file_version.FileError("InvalidArguments", file_version.failure_message(file_version.FileError("InvalidArguments", "")))
        rng = line_range.parse(args)
        expected = file_version.parse_expected_hash(args)
        file_version.validate_text(content)
        resolved = resolve_in_cwd(env, path)
        parent = os.path.dirname(resolved)
        basename = os.path.basename(resolved)
        if not parent or not basename:
            raise file_version.FileError("InvalidArguments", file_version.failure_message(file_version.FileError("InvalidArguments", "")))

        with _write_lock:
            if not os.path.isdir(parent):
                if expected is not None or rng is not None:
                    raise file_version.FileError("FileNotFound", file_version.failure_message(FileNotFoundError()))
                try:
                    os.makedirs(parent, exist_ok=True)
                except OSError as exc:
                    raise file_version.FileError("Failed", str(exc)) from exc

            try:
                lst = os.lstat(resolved)
            except FileNotFoundError:
                lst = None
            except OSError as exc:
                raise file_version.FileError("Failed", str(exc)) from exc
            if lst is not None:
                if os.path.islink(resolved):
                    raise file_version.FileError("SymbolicLink", file_version.failure_message(file_version.FileError("SymbolicLink", "")))
                if not os.path.isfile(resolved):
                    raise file_version.FileError("NotRegularFile", file_version.failure_message(file_version.FileError("NotRegularFile", "")))
                if lst.st_size > file_version.MAX_FILE_BYTES:
                    raise file_version.FileError("FileTooLarge", file_version.failure_message(file_version.FileError("FileTooLarge", "")))
            elif expected is not None or rng is not None:
                raise file_version.FileError("FileNotFound", file_version.failure_message(FileNotFoundError()))

            if lst is None:
                info = write_stream.OutputInfo(len(content.encode("utf-8")), file_version.hash_text(content))
                self._write_atomic(parent, basename, content.encode("utf-8"), expected=None, existing=None)
                return self._success_output(path, info)

            if expected is None:
                raise file_version.FileError("HashRequired", file_version.failure_message(file_version.FileError("HashRequired", "")))
            fd = _open_existing(resolved)
            try:
                stat = os.fstat(fd)
                identity = file_version.Identity.of(stat)
                if identity != file_version.Identity.of(lst):
                    raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
                size = stat.st_size
                streaming = size > STREAM_THRESHOLD or (rng is not None and len(content.encode("utf-8")) > STREAM_THRESHOLD)
                if not streaming:
                    data = _read_all(fd, size)
                    after = os.fstat(fd)
                    if file_version.Identity.of(after) != identity:
                        raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
                    original = _decode_text(data)
                    if file_version.hash_bytes(data) != expected:
                        raise file_version.FileError("HashMismatch", file_version.failure_message(file_version.FileError("HashMismatch", "")))
                    final_text = line_edit.replace(original, rng, content) if rng is not None else content
                    final_bytes = final_text.encode("utf-8")
                    info = write_stream.OutputInfo(len(final_bytes), file_version.hash_bytes(final_bytes))
                    self._write_atomic(parent, basename, final_bytes, expected=expected, existing=lst)
                else:
                    try:
                        plan: Plan = write_stream.scan(fd, identity, size, rng)
                    except RangeError as exc:
                        raise file_version.FileError(exc.kind, file_version.range_error_message(exc)) from exc
                    if plan.digest != expected:
                        raise file_version.FileError("HashMismatch", file_version.failure_message(file_version.FileError("HashMismatch", "")))
                    info = self._write_streamed_atomic(parent, basename, fd, identity, size, plan, content, expected, lst)
            finally:
                os.close(fd)
            return self._success_output(path, info)

    def _success_output(self, path: str, info: write_stream.OutputInfo) -> str:
        return f"wrote {info.byte_count} bytes to {path}\nfile_hash: {info.digest}"

    def _check_before_commit(self, resolved: str, expected: str | None) -> None:
        """写入临时文件后、替换前，确认目标仍是预期的样子。"""
        try:
            lst = os.lstat(resolved)
        except FileNotFoundError:
            if expected is None:
                return
            raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
        if expected is None:
            raise file_version.FileError("PathAlreadyExists", file_version.failure_message(file_version.FileError("PathAlreadyExists", "")))
        if os.path.islink(resolved):
            raise file_version.FileError("SymbolicLink", file_version.failure_message(file_version.FileError("SymbolicLink", "")))
        if not os.path.isfile(resolved):
            raise file_version.FileError("NotRegularFile", file_version.failure_message(file_version.FileError("NotRegularFile", "")))
        fd = _open_existing(resolved)
        try:
            if file_version.Identity.of(os.fstat(fd)) != file_version.Identity.of(lst):
                raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
            data = _read_all(fd, os.fstat(fd).st_size)
        finally:
            os.close(fd)
        if file_version.hash_bytes(data) != expected:
            raise file_version.FileError("HashMismatch", file_version.failure_message(file_version.FileError("HashMismatch", "")))

    def _write_atomic(self, parent: str, basename: str, data: bytes, *, expected: str | None, existing: os.stat_result | None) -> None:
        target = os.path.join(parent, basename)
        tmp = _temp_path(parent, basename)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.chmod(tmp, (existing.st_mode & 0o7777) if existing is not None else 0o644)
            self._check_before_commit(target, expected)
            os.replace(tmp, target)
        except BaseException:
            _unlink_quiet(tmp)
            raise

    def _write_streamed_atomic(
        self,
        parent: str,
        basename: str,
        fd: int,
        identity: file_version.Identity,
        size: int,
        plan: Plan,
        content: str,
        expected: str,
        existing: os.stat_result,
    ) -> write_stream.OutputInfo:
        target = os.path.join(parent, basename)
        tmp = _temp_path(parent, basename)
        out_fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            try:
                info = write_stream.transform(fd, identity, size, plan, content, expected, out_fd)
                os.fsync(out_fd)
            finally:
                os.close(out_fd)
            os.chmod(tmp, existing.st_mode & 0o7777)
            self._check_before_commit(target, expected)
            os.replace(tmp, target)
            return info
        except BaseException:
            _unlink_quiet(tmp)
            raise


def _open_existing(resolved: str) -> int:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        return os.open(resolved, flags)
    except FileNotFoundError as exc:
        raise file_version.FileError("FileNotFound", file_version.failure_message(FileNotFoundError())) from exc
    except OSError as exc:
        raise file_version.FileError("Failed", str(exc)) from exc


def _read_all(fd: int, size: int) -> bytes:
    chunks: list[bytes] = []
    offset = 0
    while offset < size:
        chunk = os.pread(fd, min(read_stream.CHUNK_BYTES, size - offset), offset)
        if not chunk:
            break
        chunks.append(chunk)
        offset += len(chunk)
    if offset != size:
        raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
    return b"".join(chunks)


def _decode_text(data: bytes) -> str:
    if b"\x00" in data:
        raise file_version.FileError("InvalidText", file_version.failure_message(file_version.FileError("InvalidText", "")))
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise file_version.FileError("InvalidText", file_version.failure_message(file_version.FileError("InvalidText", ""))) from exc


def _temp_path(parent: str, basename: str) -> str:
    import secrets

    return os.path.join(parent, f".{basename}.{secrets.token_hex(6)}.tmp")


def _unlink_quiet(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


tool = WriteTool()
