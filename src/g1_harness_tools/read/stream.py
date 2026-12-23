"""read 的分块扫描、完整行分页和有界稀疏索引缓存。

小文件（<= SMALL_FILE_LIMIT）一次性读入内存渲染；大文件分块扫描并记录
每 CHECKPOINT_INTERVAL 字节一条的行号/偏移检查点，后续范围读取从最近
检查点开始，不必重新扫描全文。
"""

from __future__ import annotations

import hashlib
import os
import threading
from dataclasses import dataclass, field

from . import file_version
from .file_version import FileError, Identity

MAX_OUTPUT_BYTES = 256 * 1024
BODY_LIMIT = MAX_OUTPUT_BYTES - 512
CHUNK_BYTES = 64 * 1024
SMALL_FILE_LIMIT = 4 * 1024 * 1024
CHECKPOINT_INTERVAL = 1024 * 1024
MAX_CHECKPOINTS = 513
_CACHE_SLOTS = 8


@dataclass(frozen=True, slots=True)
class Request:
    """一次 read 的分页请求：起始行、行数与空文件是否可读。"""
    start_line: int = 1
    line_count: int | None = None
    allow_empty: bool = True


@dataclass(frozen=True, slots=True)
class Page:
    """一页 read 结果：正文、返回行数、下一行号、总行数与文件摘要。"""
    body: str
    returned_lines: int
    next_start_line: int | None
    total_lines: int
    digest: str


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """大文件索引的一个检查点：起始行号与字节偏移。"""
    line: int
    offset: int


@dataclass(slots=True)
class Metadata:
    """大文件的元数据：身份、摘要、总行数与检查点列表。"""
    identity: Identity
    digest: str
    total_lines: int
    checkpoints: list[Checkpoint] = field(default_factory=list)


_cache_lock = threading.Lock()
_cache_entries: list[tuple[str, Metadata] | None] = [None] * _CACHE_SLOTS
_cache_stamp = 0


def _path_key(path: str) -> str:
    return os.path.realpath(path)


def lookup(path: str, identity: Identity) -> Metadata | None:
    """按路径与文件身份查缓存的元数据；未命中返回 None。"""
    global _cache_stamp
    key = _path_key(path)
    with _cache_lock:
        for index, entry in enumerate(_cache_entries):
            if entry is None:
                continue
            entry_key, metadata = entry
            if entry_key == key and metadata.identity == identity:
                _cache_stamp += 1
                # LRU：命中挪到队尾。
                _cache_entries.pop(index)
                _cache_entries.append(entry)
                return metadata
    return None


def remember(path: str, metadata: Metadata) -> None:
    """把元数据写入 LRU 缓存（同身份同路径覆盖）。"""
    global _cache_stamp
    key = _path_key(path)
    with _cache_lock:
        for index, entry in enumerate(_cache_entries):
            if entry is not None and entry[0] == key and entry[1].identity == metadata.identity:
                _cache_entries.pop(index)
                break
        else:
            if len(_cache_entries) >= _CACHE_SLOTS:
                _cache_entries.pop(0)
        _cache_entries.append((key, metadata))
        _cache_stamp += 1


class _PageBuilder:
    """按请求行范围累积响应正文；单行或总量超过上限时停止并报 OutputTooLarge。"""

    def __init__(self, request: Request) -> None:
        self.request = request
        self.parts: list[str] = []
        self.size = 0
        self.returned = 0
        self.active_line = False
        self.line_number = 0
        self.line_start_size = 0
        self.stopped_for_size = False

    def should_capture(self, line_number: int) -> bool:
        """该行是否落在请求范围内且未因体积超限而停止。"""
        if self.stopped_for_size or line_number < self.request.start_line:
            return False
        if self.request.line_count is not None and line_number - self.request.start_line >= self.request.line_count:
            return False
        return True

    def begin_line(self, line_number: int) -> None:
        """开始一行：写入行号前缀，超出响应上限则回滚并停止。"""
        if self.active_line and self.line_number == line_number:
            return
        if not self.should_capture(line_number):
            return
        self.line_number = line_number
        self.line_start_size = self.size
        self.active_line = True
        prefix = f"{line_number}: "
        if len(prefix) > BODY_LIMIT - self.size:
            self._drop_line()
            return
        self.parts.append(prefix)
        self.size += len(prefix)

    def add_text(self, text: str) -> None:
        """追加当前行的正文片段；超出响应上限时丢弃半行并停止。"""
        if not self.active_line or not text:
            return
        if len(text) > BODY_LIMIT - self.size:
            self._drop_line()
            return
        self.parts.append(text)
        self.size += len(text)

    def end_line(self, terminated: bool) -> None:
        """结束当前行：保留一致换行风格，计数并按行数上限停住。"""
        if not self.active_line:
            return
        if terminated and self.size > self.line_start_size and self.parts[-1].endswith("\r"):
            last = self.parts[-1]
            self.parts[-1] = last[:-1]
            self.size -= 1
        if self.size == BODY_LIMIT:
            self._drop_line()
            return
        self.parts.append("\n")
        self.size += 1
        self.active_line = False
        self.returned += 1
        if self.request.line_count is not None and self.returned >= self.request.line_count:
            self.stopped_for_size = True

    def _drop_line(self) -> None:
        # 回滚到本行开头：已追加的 prefix/正文都丢弃。
        while self.size > self.line_start_size and self.parts:
            piece = self.parts.pop()
            self.size -= len(piece)
        self.active_line = False
        self.stopped_for_size = True

    def finish(self, total_lines: int, digest: str) -> Page:
        """产出本页结果；请求的行因过大完全放不下时抛 OutputTooLarge。"""
        available = 0 if self.request.start_line > total_lines else total_lines - self.request.start_line + 1
        requested = available if self.request.line_count is None else min(self.request.line_count, available)
        if self.returned == 0 and requested > 0:
            raise FileError(
                "OutputTooLarge",
                "a requested line is too large to fit within the 256 KiB read response; choose another range",
            )
        next_line = self.request.start_line + self.returned if self.returned < requested else None
        return Page("".join(self.parts), self.returned, next_line, total_lines, digest)


def _count_lines(contents: str) -> int:
    if not contents:
        return 0
    return contents.count("\n") + (0 if contents.endswith("\n") else 1)


def _validate_request(request: Request, total_lines: int) -> None:
    if request.start_line == 0 or (request.line_count is not None and request.line_count == 0):
        raise FileError("InvalidRange", file_version.range_error_message(file_version.RangeError("InvalidRange")))
    if total_lines == 0:
        if request.allow_empty and request.start_line == 1 and request.line_count is None:
            return
        raise FileError("RangeOutOfBounds", file_version.range_error_message(file_version.RangeError("RangeOutOfBounds")))
    if request.start_line > total_lines:
        raise FileError("RangeOutOfBounds", file_version.range_error_message(file_version.RangeError("RangeOutOfBounds")))


def _feed_chunk(
    builder: _PageBuilder,
    text: str,
    base_offset: int,
    file_size: int,
    state: list[int | bool],
    checkpoints: list[Checkpoint] | None,
    next_checkpoint: list[int] | None,
) -> None:
    """把一块文本按行喂给 builder；state = [line_number, line_has_bytes]。

    text 必须在本函数内完成完整 UTF-8 解码（跨块的不完整码点由调用方保留拼接）。
    """
    line_number = state[0]
    line_has_bytes = bool(state[1])
    cursor = 0
    length = len(text)
    while cursor < length:
        newline = text.find("\n", cursor)
        if newline == -1:
            tail = text[cursor:]
            if tail:
                builder.begin_line(int(line_number))
                builder.add_text(tail)
                line_has_bytes = True
            break
        segment = text[cursor:newline]
        builder.begin_line(int(line_number))
        builder.add_text(segment)
        builder.end_line(True)
        line_has_bytes = False
        line_number = int(line_number) + 1
        if checkpoints is not None and next_checkpoint is not None:
            next_offset = base_offset + newline + 1
            if next_offset < file_size and next_offset >= next_checkpoint[0] and len(checkpoints) < MAX_CHECKPOINTS:
                checkpoints.append(Checkpoint(line_number, next_offset))
                next_checkpoint[0] = next_offset + CHECKPOINT_INTERVAL
        cursor = newline + 1
    state[0] = line_number
    state[1] = line_has_bytes


def render_buffer(contents: bytes, request: Request) -> Page:
    """小文件路径：整份内容已在内存。"""
    text = _decode_text(contents)
    total_lines = _count_lines(text)
    _validate_request(request, total_lines)
    builder = _PageBuilder(request)
    state: list[int | bool] = [1, False]
    _feed_chunk(builder, text, 0, len(contents), state, None, None)
    if state[1]:
        builder.begin_line(int(state[0]))
        builder.end_line(False)
    return builder.finish(total_lines, file_version.hash_bytes(contents))


def _decode_text(contents: bytes) -> str:
    if b"\x00" in contents:
        raise FileError("InvalidText", "file and content must be UTF-8 text without NUL bytes")
    if len(contents) > file_version.MAX_FILE_BYTES:
        raise FileError("FileTooLarge", "file or generated content exceeds 512 MiB")
    try:
        return contents.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FileError("InvalidText", "file and content must be UTF-8 text without NUL bytes") from exc


def scan_and_remember(file: int, path: str, identity: Identity, size: int, request: Request) -> Page:
    """大文件首读：分块扫描，建立检查点索引并缓存 metadata，同时渲染请求范围。"""
    builder = _PageBuilder(request)
    checkpoints: list[Checkpoint] = []
    if size != 0:
        checkpoints.append(Checkpoint(1, 0))
    next_checkpoint = [CHECKPOINT_INTERVAL]
    hasher = hashlib.sha256()
    state: list[int | bool] = [1, False]
    offset = 0
    pending = b""
    base_offset = 0
    while offset < size:
        want = min(CHUNK_BYTES, size - offset)
        chunk = os.pread(file, want, offset)
        if not chunk:
            raise FileError("FileChanged", file_version.failure_message(FileError("FileChanged", "")))
        hasher.update(chunk)
        data = pending + chunk
        # 只消费完整 UTF-8 码点；末尾不完整字节留到下一块。
        cut = _complete_utf8_cut(data)
        pending = data[cut:]
        if cut:
            text = data[:cut].decode("utf-8")
            _feed_chunk(builder, text, base_offset, size, state, checkpoints, next_checkpoint)
            base_offset += cut
        offset += len(chunk)
    if pending:
        raise FileError("InvalidText", "file and content must be UTF-8 text without NUL bytes")
    try:
        st = os.fstat(file)
    except OSError as exc:
        raise FileError("FileChanged", str(exc)) from exc
    if Identity.of(st) != identity:
        raise FileError("FileChanged", file_version.failure_message(FileError("FileChanged", "")))
    if state[1]:
        builder.begin_line(int(state[0]))
        builder.end_line(False)
        state[0] = int(state[0]) + 1
    total_lines = int(state[0]) - 1
    digest = hasher.hexdigest()
    _validate_request(request, total_lines)
    metadata = Metadata(identity=identity, digest=digest, total_lines=total_lines, checkpoints=checkpoints)
    remember(path, metadata)
    return builder.finish(total_lines, digest)


def _complete_utf8_cut(data: bytes) -> int:
    """返回 data 中完整 UTF-8 码点的字节长度上界（最多回退 3 字节）。"""
    length = len(data)
    if length == 0:
        return 0
    # 从末尾向前找最多 3 个续字节，再看导字节需要的长度。
    candidate = length
    count = 0
    while candidate > 0 and count < 3 and (data[candidate - 1] & 0xC0) == 0x80:
        candidate -= 1
        count += 1
    if candidate == 0:
        return 0
    lead = data[candidate - 1]
    if 0xC2 <= lead <= 0xDF:
        expected = 2
    elif 0xE0 <= lead <= 0xEF:
        expected = 3
    elif 0xF0 <= lead <= 0xF4:
        expected = 4
    else:
        return length
    available = length - (candidate - 1)
    return length - available if available < expected else length


def render_cached(file: int, path: str, metadata: Metadata, identity: Identity, size: int, request: Request) -> Page:
    """从最近检查点开始渲染请求范围；返回前再次校验文件身份。"""
    _validate_request(request, metadata.total_lines)
    if metadata.total_lines == 0:
        builder = _PageBuilder(request)
        return builder.finish(0, metadata.digest)

    checkpoint = metadata.checkpoints[0] if metadata.checkpoints else Checkpoint(1, 0)
    for candidate in metadata.checkpoints:
        if candidate.line > request.start_line:
            break
        checkpoint = candidate

    builder = _PageBuilder(request)
    state: list[int | bool] = [checkpoint.line, False]
    offset = checkpoint.offset
    pending = b""
    base_offset = checkpoint.offset
    while offset < size and not builder.stopped_for_size:
        want = min(CHUNK_BYTES, size - offset)
        chunk = os.pread(file, want, offset)
        if not chunk:
            raise FileError("FileChanged", file_version.failure_message(FileError("FileChanged", "")))
        data = pending + chunk
        cut = _complete_utf8_cut(data)
        pending = data[cut:]
        if cut:
            text = data[:cut].decode("utf-8")
            _feed_chunk(builder, text, base_offset, size, state, None, None)
            base_offset += cut
        offset += len(chunk)
    if not builder.stopped_for_size:
        if pending:
            raise FileError("InvalidText", "file and content must be UTF-8 text without NUL bytes")
        if state[1]:
            builder.begin_line(int(state[0]))
            builder.end_line(False)
    st = os.fstat(file)
    if Identity.of(st) != identity:
        raise FileError("FileChanged", file_version.failure_message(FileError("FileChanged", "")))
    return builder.finish(metadata.total_lines, metadata.digest)
