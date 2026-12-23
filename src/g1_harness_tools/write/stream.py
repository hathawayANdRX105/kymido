"""write 的大文件范围定位、变换复制和原子临时文件输出。

语义与 `line_edit.replace` 一致：保留区间之外的原始字节、附近换行风格与 EOF
换行状态。大文件不在内存里整份加载，按 64 KiB 块流式复制到临时文件。
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from ..read import file_version, line_range
from ..read.line_range import Range

CHUNK_BYTES = 64 * 1024


@dataclass(frozen=True, slots=True)
class Plan:
    """大文件范围改写的计划：字节区间、摘要、换行风格与前后缀状态。"""
    span: line_range.Span
    prefix_trim_bytes: int
    digest: str
    newline: str
    prefix_ends_newline: bool
    terminated: bool
    whole_file: bool

    def suffix_len(self, size: int) -> int:
        """区间之后需要原样复制的字节数。"""
        return size - self.span.end


@dataclass(frozen=True, slots=True)
class OutputInfo:
    """写入结果的字节数与新文件摘要。"""
    byte_count: int
    digest: str


class _LineScan:
    """单遍扫描回调。"""

    def __init__(self, fd: int, identity: file_version.Identity, size: int, requested: Range | None) -> None:
        self.fd = fd
        self.identity = identity
        self.size = size
        self.requested = requested
        self.hasher = hashlib.sha256()
        self.total_lines = 0
        self.line_number = 1
        self.line_start = 0
        self.previous_byte: int | None = None
        self.last_newline = "\n"
        self.selected_newline: str | None = None
        self.start_offset: int | None = None
        self.end_offset: int | None = None
        self.prefix_ends_newline = False
        self.prefix_width = 0
        self.terminated = False
        if requested is None or requested.start_line == 1:
            self.start_offset = 0
        if requested is not None and requested.line_count == 0 and requested.start_line == 1:
            self.end_offset = 0
        if requested is None:
            self.start_offset = 0

    def _capture_start(self, next_line_offset: int, prefix_ends_newline: bool, prefix_width: int) -> None:
        """新行起点：若正是请求的 start_line，记录区间起点。"""
        if self.requested is None:
            return
        if self.start_offset is None and self.line_number == self.requested.start_line:
            self.start_offset = next_line_offset
            self.prefix_ends_newline = prefix_ends_newline
            self.prefix_width = prefix_width
        if self.requested.line_count == 0 and self.start_offset is not None:
            self.end_offset = self.start_offset

    def on_newline(self, absolute_newline: int, crlf: bool) -> None:
        """遇到换行：记录附近换行风格、定位请求区间终点并推进行号。"""
        requested = self.requested
        if requested is not None and self.start_offset is not None and self.selected_newline is None and absolute_newline >= self.start_offset:
            self.selected_newline = "\r\n" if crlf else "\n"
        if requested is not None and requested.line_count > 0 and self.line_number >= requested.start_line:
            if self.line_number - requested.start_line == requested.line_count - 1:
                self.end_offset = absolute_newline + 1
        self.total_lines += 1
        self.line_number += 1
        next_start = absolute_newline + 1
        self.line_start = next_start
        self.last_newline = "\r\n" if crlf else "\n"
        self._capture_start(next_start, prefix_ends_newline=True, prefix_width=2 if crlf else 1)
        self.previous_byte = 0x0A

    def on_eof_line(self) -> None:
        """文件末尾没有换行符的最后一行。"""
        self.total_lines += 1
        width = 2 if self.last_newline == "\r\n" else (1 if self.line_start > 0 else 0)
        self._capture_start(self.line_start, prefix_ends_newline=self.line_start > 0, prefix_width=width)
        requested = self.requested
        if requested is not None and requested.line_count > 0 and self.line_number >= requested.start_line:
            if self.line_number - requested.start_line == requested.line_count - 1:
                self.end_offset = self.size


def scan(fd: int, identity: file_version.Identity, size: int, requested: Range | None) -> Plan:
    """扫描文件得到行区间对应的字节范围、整体 sha256 与新行风格。"""
    state = _LineScan(fd, identity, size, requested)
    offset = 0
    line_has_bytes = False
    while offset < size:
        chunk = os.pread(fd, min(CHUNK_BYTES, size - offset), offset)
        if not chunk:
            raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
        state.hasher.update(chunk)
        cursor = 0
        while cursor < len(chunk):
            newline_at = chunk.find(b"\n", cursor)
            if newline_at == -1:
                if len(chunk) - cursor > 0:
                    line_has_bytes = True
                break
            if newline_at > cursor:
                line_has_bytes = True
            absolute_newline = offset + newline_at
            crlf = (chunk[newline_at - 1] == 0x0D) if newline_at > 0 else (state.previous_byte == 0x0D)
            state.on_newline(absolute_newline, crlf)
            cursor = newline_at + 1
            line_has_bytes = False
        if chunk:
            state.previous_byte = chunk[-1]
        offset += len(chunk)

    try:
        after = os.fstat(fd)
    except OSError as exc:
        raise file_version.FileError("FileChanged", str(exc)) from exc
    if file_version.Identity.of(after) != identity:
        raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
    state.terminated = state.previous_byte == 0x0A
    if line_has_bytes:
        state.on_eof_line()
    digest = state.hasher.hexdigest()

    if requested is None:
        return Plan(
            span=line_range.Span(0, size, 0 if state.total_lines == 0 else 1, state.total_lines),
            prefix_trim_bytes=0,
            digest=digest,
            newline="\n",
            prefix_ends_newline=False,
            terminated=state.terminated,
            whole_file=True,
        )

    # 校验请求范围落在文件内（写入：不允许越界，允许在 EOF 之后一行插入）。
    if requested.start_line == 0:
        raise line_range.RangeError("InvalidRange")
    skipped = requested.start_line - 1
    if skipped > state.total_lines:
        raise line_range.RangeError("RangeOutOfBounds")
    if requested.line_count > state.total_lines - skipped:
        raise line_range.RangeError("RangeOutOfBounds")
    if state.start_offset is None and requested.start_line == state.total_lines + 1:
        state.start_offset = size
        state.prefix_ends_newline = state.terminated
        state.prefix_width = len(state.last_newline) if state.terminated else 0
    start = state.start_offset
    if start is None:
        raise line_range.RangeError("RangeOutOfBounds")
    end = state.end_offset if requested.line_count > 0 else start
    if end is None or end < start:
        raise line_range.RangeError("RangeOutOfBounds")
    span = line_range.Span(start, end, requested.start_line, requested.line_count)
    suffix_empty = end == size
    return Plan(
        span=span,
        prefix_trim_bytes=min(state.prefix_width, start) if requested.line_count > 0 and suffix_empty and not state.terminated else 0,
        digest=digest,
        newline=state.selected_newline or state.last_newline,
        prefix_ends_newline=state.prefix_ends_newline,
        terminated=state.terminated,
        whole_file=False,
    )


def _write_replacement(sink: "_Sink", content: str, plan: Plan, source_size: int) -> None:
    if not content:
        return
    if plan.span.start > 0 and not plan.prefix_ends_newline:
        sink.append(plan.newline.encode("ascii"))
    lines = list(line_range.iter_lines(content))
    for line in lines:
        sink.append(content[line.start : line.content_end].encode("utf-8"))
        if line.end < len(content) or plan.suffix_len(source_size) > 0 or plan.terminated:
            sink.append(plan.newline.encode("ascii"))


class _Sink:
    def __init__(self, file: int) -> None:
        self.file = file
        self.hasher = hashlib.sha256()
        self.total = 0
        self._buffer = bytearray()

    def append(self, data: bytes) -> None:
        """追加输出字节：超限报 FileTooLarge，缓冲区满时刷盘。"""
        if not data:
            return
        if self.total + len(data) > file_version.MAX_FILE_BYTES:
            raise file_version.FileError("FileTooLarge", file_version.failure_message(file_version.FileError("FileTooLarge", "")))
        self._buffer.extend(data)
        if len(self._buffer) >= CHUNK_BYTES:
            self.flush()

    def flush(self) -> None:
        """把缓冲区写入目标文件并更新摘要与总字节数。"""
        if not self._buffer:
            return
        view = bytes(self._buffer)
        written = os.write(self.file, view)
        if written != len(view):
            raise file_version.FileError("Failed", "short write")
        self.hasher.update(view)
        self.total += len(view)
        self._buffer.clear()

    def finish(self) -> OutputInfo:
        """刷出剩余缓冲并返回写入字节数与 SHA-256 摘要。"""
        self.flush()
        return OutputInfo(self.total, self.hasher.hexdigest())


def transform(fd: int, identity: file_version.Identity, size: int, plan: Plan, content: str, expected: str, dest_fd: int) -> OutputInfo:
    """按 plan 把原文件区间替换为 content，流式写到 dest_fd。"""
    sink = _Sink(dest_fd)
    source_hasher = hashlib.sha256()
    replacement_written = False
    prefix_end = plan.span.start - plan.prefix_trim_bytes if not content else plan.span.start

    if plan.whole_file:
        sink.append(content.encode("utf-8"))
        replacement_written = True
    elif prefix_end == 0:
        _write_replacement(sink, content, plan, size)
        replacement_written = True

    offset = 0
    while offset < size:
        chunk = os.pread(fd, min(CHUNK_BYTES, size - offset), offset)
        if not chunk:
            raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
        source_hasher.update(chunk)
        chunk_start = offset
        chunk_end = offset + len(chunk)
        if not replacement_written:
            if chunk_start < prefix_end:
                upto = min(chunk_end, prefix_end)
                sink.append(chunk[: upto - chunk_start])
            if chunk_end >= prefix_end:
                _write_replacement(sink, content, plan, size)
                replacement_written = True
        suffix_start = max(chunk_start, plan.span.end)
        if chunk_end > suffix_start:
            sink.append(chunk[suffix_start - chunk_start :])
        offset = chunk_end

    if not replacement_written:
        _write_replacement(sink, content, plan, size)
    if source_hasher.hexdigest() != expected:
        raise file_version.FileError("HashMismatch", file_version.failure_message(file_version.FileError("HashMismatch", "")))
    after = os.fstat(fd)
    if file_version.Identity.of(after) != identity:
        raise file_version.FileError("FileChanged", file_version.failure_message(file_version.FileError("FileChanged", "")))
    return sink.finish()
