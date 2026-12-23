"""write 的小文件行区间替换与换行状态保留。"""

from __future__ import annotations

from ..read import file_version, line_range
from ..read.line_range import Range


def _newline_near(contents: str, offset: int) -> str:
    newline = contents.find("\n", offset)
    if newline == -1:
        newline = contents.rfind("\n", 0, offset)
    if newline == -1:
        return "\n"
    return "\r\n" if newline > 0 and contents[newline - 1] == "\r" else "\n"


def replace(contents: str, rng: Range, replacement: str) -> str:
    """小文件范围改写保留区间之外的原始字节及 EOF 换行状态。"""
    file_version.validate_text(contents)
    file_version.validate_text(replacement)
    span = line_range.select(contents, rng, line_range.Selection.WRITE)
    newline = _newline_near(contents, span.start)
    terminated = contents.endswith("\n")
    prefix = contents[: span.start]
    suffix = contents[span.end :]

    if rng.line_count > 0 and replacement == "" and suffix == "" and not terminated:
        if prefix.endswith("\r\n"):
            prefix = prefix[:-2]
        elif prefix.endswith("\n"):
            prefix = prefix[:-1]

    out: list[str] = [prefix]
    size = len(prefix.encode("utf-8"))
    max_bytes = file_version.MAX_FILE_BYTES

    def emit(text: str) -> None:
        """追加改写片段并检查最大文件体积。"""
        nonlocal size
        size += len(text.encode("utf-8"))
        if size > max_bytes:
            raise file_version.FileError("FileTooLarge", file_version.failure_message(file_version.FileError("FileTooLarge", "")))
        out.append(text)

    if replacement:
        if prefix and not prefix.endswith("\n"):
            emit(newline)
        rep_lines = list(line_range.iter_lines(replacement))
        for line in rep_lines:
            emit(replacement[line.start : line.content_end])
            if line.end < len(replacement) or suffix or terminated:
                emit(newline)
    emit(suffix)
    return "".join(out)
