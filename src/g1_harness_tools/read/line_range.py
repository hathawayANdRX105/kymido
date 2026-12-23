"""read 输出与 write 输入共用的物理行坐标。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from typing import Any


class RangeError(ValueError):
    """InvalidArguments / InvalidRange / RangeOutOfBounds。"""

    def __init__(self, kind: str, message: str = "") -> None:
        super().__init__(message or kind)
        self.kind = kind


@dataclass(frozen=True, slots=True)
class Range:
    """起点从 1 开始，数量为 0 时表示写入前的插入位置。"""

    start_line: int
    line_count: int


@dataclass(frozen=True, slots=True)
class Line:
    """行正文不含 CRLF 或 LF，end 则包含行尾，便于保留未修改的原始字节。"""

    start: int
    content_end: int
    end: int


@dataclass(frozen=True, slots=True)
class Span:
    """区间两端都是原始字节偏移，end 不包含。"""

    start: int
    end: int
    start_line: int
    line_count: int


class Selection(Enum):
    """行范围选择模式：read 可在 EOF 收尾，write 必须完整落在文件内。"""
    READ = "read"
    WRITE = "write"


def iter_lines(contents: str) -> Iterator[Line]:
    """按物理行遍历，末尾终止符不会产生额外空行。"""
    offset = 0
    length = len(contents)
    while offset < length:
        start = offset
        newline = contents.find("\n", start)
        end = newline + 1 if newline != -1 else length
        content_end = newline if newline != -1 else end
        if newline != -1 and content_end > start and contents[content_end - 1] == "\r":
            content_end -= 1
        offset = end
        yield Line(start, content_end, end)


def parse(args: dict[str, Any]) -> Range | None:
    """省略范围表示全文，只传起点表示一行，数量不能独立出现。"""
    start_value = args.get("start_line")
    count_value = args.get("line_count")
    if start_value is None:
        if count_value is not None:
            raise RangeError("InvalidRange")
        return None
    if isinstance(start_value, bool) or not isinstance(start_value, int):
        raise RangeError("InvalidRange")
    if count_value is None:
        line_count_value = 1
    elif isinstance(count_value, bool) or not isinstance(count_value, int):
        raise RangeError("InvalidRange")
    else:
        line_count_value = count_value
    if start_value < 1 or line_count_value < 0:
        raise RangeError("InvalidRange")
    return Range(start_value, line_count_value)


def count(contents: str) -> int:
    """空文件为 0 行，非空末行即使没有终止符也算一行。"""
    if not contents:
        return 0
    return contents.count("\n") + (0 if contents.endswith("\n") else 1)


def selected_count(requested: Range, total_lines: int, selection: Selection) -> int:
    """读取范围在 EOF 收尾，写入范围必须完整落在文件内。"""
    if requested.start_line == 0:
        raise RangeError("InvalidRange")
    skipped = requested.start_line - 1
    if skipped > total_lines:
        raise RangeError("RangeOutOfBounds")
    if selection is Selection.READ and requested.line_count == 0:
        raise RangeError("InvalidRange")
    if requested.line_count != 0 and skipped == total_lines:
        raise RangeError("RangeOutOfBounds")
    if selection is Selection.WRITE and requested.line_count > total_lines - skipped:
        raise RangeError("RangeOutOfBounds")
    return min(requested.line_count, total_lines - skipped)


def select(contents: str, rng: Range | None, selection: Selection) -> Span:
    """将行区间换算为原始字节区间，拒绝写越界及无效插入位置。"""
    total = count(contents)
    if rng is None:
        return Span(0, len(contents), 0 if total == 0 else 1, total)
    selected = selected_count(rng, total, selection)
    skipped = rng.start_line - 1
    lines = iter_lines(contents)
    offset = 0
    for _ in range(skipped):
        line = next(lines, None)
        if line is None:
            break
        offset = line.end
    start = offset
    for _ in range(selected):
        line = next(lines, None)
        if line is None:
            break
        offset = line.end
    return Span(start, offset, rng.start_line, selected)
