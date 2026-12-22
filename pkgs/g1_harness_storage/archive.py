"""归档快照的编解码：entries ↔ 行分隔 JSON ↔ zstd。

这里只做纯数据变换，不接触 SQLite 或磁盘；事务与冷文件读写由 storage 层负责。
快照格式：每个 entry 一行 JSON，字段名即 Entry 字段名。
zstd 使用标准库 `compression.zstd`，压缩级别 3；解压后的明文体积有上限，
用于防压缩炸弹。
"""

from __future__ import annotations

import hashlib
import json
from compression import zstd as _zstd
from dataclasses import asdict, dataclass

CODEC = "zstd"
ZSTD_LEVEL = 3
# 冷快照的压缩文件读取上限；与解压上限分开，避免先无界读入磁盘文件。
MAX_COMPRESSED_BYTES = 256 * 1024 * 1024
# 单次解压允许的最大明文体积；防止压缩炸弹。
_MAX_SNAPSHOT_DECOMPRESSED_BYTES = 256 * 1024 * 1024


class InvalidSnapshot(Exception):
    """归档快照编解码失败（畸形、损坏或超限）。"""
    pass


@dataclass(frozen=True, slots=True)
class Entry:
    """一条 entries 行的可序列化投影。恢复时按 seq 升序写回。"""

    seq: int
    parent_seq: int | None = None
    branch_id: str = "main"
    epoch: int = 1
    turn_id: int = 0
    kind: str = ""
    payload: str = ""
    tool_call_id: str | None = None
    uuid: str | None = None
    created_at: int = 0


def encode(entries: list[Entry]) -> str:
    """行分隔 JSON；每行一个 Entry。"""
    lines: list[str] = []
    for entry in entries:
        lines.append(json.dumps(asdict(entry), ensure_ascii=False, separators=(",", ":")))
    return "".join(line + "\n" for line in lines)


def decode(raw: str) -> list[Entry]:
    """把行分隔 JSON 解码成 Entry 列表。"""
    entries: list[Entry] = []
    for line in raw.split("\n"):
        if not line:
            continue
        try:
            data = json.loads(line)
        except ValueError as exc:
            raise InvalidSnapshot("invalid snapshot line") from exc
        if not isinstance(data, dict):
            raise InvalidSnapshot("invalid snapshot entry")
        try:
            entries.append(
                Entry(
                    seq=int(data["seq"]),
                    parent_seq=None if data.get("parent_seq") is None else int(data["parent_seq"]),
                    branch_id=str(data.get("branch_id", "main")),
                    epoch=int(data.get("epoch", 1)),
                    turn_id=int(data.get("turn_id", 0)),
                    kind=str(data.get("kind", "")),
                    payload=str(data.get("payload", "")),
                    tool_call_id=None if data.get("tool_call_id") is None else str(data["tool_call_id"]),
                    uuid=None if data.get("uuid") is None else str(data["uuid"]),
                    created_at=int(data.get("created_at", 0)),
                )
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidSnapshot("invalid snapshot entry") from exc
    return entries


def sha256_hex(raw: str) -> str:
    """明文 JSON 的 SHA-256 小写十六进制摘要。"""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compress(raw: str) -> bytes:
    """zstd (level 3) 压缩。"""
    try:
        return _zstd.compress(raw.encode("utf-8"), ZSTD_LEVEL)
    except Exception as exc:  # noqa: BLE001 - zstd 错误统一为 InvalidSnapshot
        raise InvalidSnapshot(str(exc)) from exc


def decompress(blob: bytes) -> str:
    """zstd 解压；拒绝未知体积或超限的明文。"""
    try:
        info = _zstd.get_frame_info(blob)
    except Exception as exc:  # noqa: BLE001
        raise InvalidSnapshot(str(exc)) from exc
    size = info.decompressed_size
    if size is None or size < 0 or size > _MAX_SNAPSHOT_DECOMPRESSED_BYTES:
        raise InvalidSnapshot("invalid frame size")
    try:
        out = _zstd.decompress(blob)
    except Exception as exc:  # noqa: BLE001
        raise InvalidSnapshot(str(exc)) from exc
    if len(out) > _MAX_SNAPSHOT_DECOMPRESSED_BYTES:
        raise InvalidSnapshot("snapshot too large")
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidSnapshot("invalid utf-8") from exc
