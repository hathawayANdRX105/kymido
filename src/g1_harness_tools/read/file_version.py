"""read 发布、write 校验的文件版本、文本完整性和摘要语义。"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from g0_core.harness_types.tool_contract import Call

from .line_range import RangeError as RangeError


class FileError(Exception):
    """带稳定错误消息的失败；`message` 直接回给模型。"""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


MAX_FILE_BYTES = 512 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Identity:
    """内容相同且元数据稳定时，可复用已验证的摘要和稀疏行索引。"""

    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int

    @classmethod
    def of(cls, st: os.stat_result) -> Identity:
        """从 stat 结果构造文件身份。"""
        return cls(inode=st.st_ino, size=st.st_size, mtime_ns=st.st_mtime_ns, ctime_ns=st.st_ctime_ns)


def same_identity(left: Identity, right: Identity) -> bool:
    """两个文件身份（inode/大小/时间）是否相同。"""
    return left == right


def hash_bytes(contents: bytes) -> str:
    """字节内容的 SHA-256 小写十六进制摘要。"""
    return hashlib.sha256(contents).hexdigest()


def hash_text(contents: str) -> str:
    """文本内容（UTF-8）的 SHA-256 小写十六进制摘要。"""
    return hash_bytes(contents.encode("utf-8"))


def validate_text(contents: str) -> None:
    """文件与内容必须是 UTF-8 文本、不含 NUL，且不超过 512 MiB。"""
    raw = contents.encode("utf-8") if isinstance(contents, str) else contents
    if len(raw) > MAX_FILE_BYTES:
        raise FileError("FileTooLarge", "file or generated content exceeds 512 MiB")
    if b"\x00" in raw:
        raise FileError("InvalidText", "file and content must be UTF-8 text without NUL bytes")


def parse_expected_hash(args: dict[str, object]) -> str | None:
    """解析 expected_hash：None 表示未提供，非法抛 FileError。"""
    value = args.get("expected_hash")
    if value is None:
        return None
    if not isinstance(value, str) or len(value) != 64:
        raise FileError("InvalidHash", "expected_hash must contain all 64 hexadecimal characters from read's file_hash")
    try:
        int(value, 16)
    except ValueError as exc:
        raise FileError("InvalidHash", "expected_hash must contain all 64 hexadecimal characters from read's file_hash") from exc
    return value.lower()


_FAILURE_MESSAGES: dict[str, str] = {
    "InvalidArguments": "invalid arguments: expected a non-empty path and valid tool arguments",
    "InvalidRange": "invalid range: offset must be positive; limit requires offset and must be positive for read or non-negative for write",
    "RenamedRangeArguments": "range arguments were renamed: use offset and limit instead of start_line and line_count",
    "RangeOutOfBounds": "line range is outside the file; read the current file and retry",
    "InvalidHash": "expected_hash must contain all 64 hexadecimal characters from read's file_hash",
    "HashRequired": "expected_hash is required to modify an existing file; read it first",
    "HashMismatch": "file changed; read the target range again and retry with its file_hash",
    "FileChanged": "file changed; read the target range again and retry with its file_hash",
    "FileNotFound": "no such file",
    "FileTooLarge": "file or generated content exceeds 512 MiB",
    "OutputTooLarge": "a requested line is too large to fit within the 256 KiB read response; choose another range",
    "InvalidText": "file and content must be UTF-8 text without NUL bytes",
    "NotRegularFile": "path is not a regular file",
    "SymbolicLink": "write refuses a symbolic link at the destination path",
    "PathAlreadyExists": "destination already exists; read it first and supply expected_hash",
    "OutsideCwd": "path is outside the session cwd",
}


def failure_message(exc: BaseException) -> str:
    """把内部错误映射成回给模型的稳定文本。"""
    match exc:
        case FileError(kind=kind, message=message):
            return message or _FAILURE_MESSAGES.get(kind, kind)
        case RangeError(kind=kind):
            return _FAILURE_MESSAGES.get(kind, kind)
        case FileNotFoundError():
            return _FAILURE_MESSAGES["FileNotFound"]
        case IsADirectoryError():
            return _FAILURE_MESSAGES["NotRegularFile"]
        case PermissionError():
            return str(exc) or "permission denied"
        case OSError(strerror=strerror):
            return strerror or exc.__class__.__name__
        case _:
            return str(exc) or exc.__class__.__name__


def parse_call_arguments(call: Call) -> dict[str, object]:
    """解析 tool.arguments；非对象或非法 JSON 抛 InvalidArguments。"""
    import json

    try:
        value = json.loads(call.arguments)
    except (ValueError, TypeError) as exc:
        raise FileError("InvalidArguments", _FAILURE_MESSAGES["InvalidArguments"]) from exc
    if not isinstance(value, dict):
        raise FileError("InvalidArguments", _FAILURE_MESSAGES["InvalidArguments"])
    return value


def range_error_message(exc: RangeError) -> str:
    """RangeError → 稳定错误文本。"""
    return _FAILURE_MESSAGES.get(exc.kind, exc.kind)
