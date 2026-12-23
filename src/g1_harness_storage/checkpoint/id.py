"""UUID6 / UUID7 生成与比较：checkpoint_id 必须「字典序 = 时间序」。

状态快照用 uuid6 作 checkpoint_id，运行标识与消息记录用 uuid7。
两者都满足「字符串排序即时间排序」，这是 `ORDER BY checkpoint_id DESC LIMIT 1`
等于「最新一帧」这条 SQL 正确性的唯一依据。
- uuid7: 48-bit 毫秒 | ver=7 | 12-bit rand_a | var=10 | 62-bit rand_b
- uuid6: 48-bit 毫秒 | ver=6 | 12-bit rand_a | var=10 | 62-bit rand_b
"""

from __future__ import annotations

import os
import time
import uuid

_VERSION_MASK = 0x0F
_TIMESTAMP_MAX = (1 << 48) - 1


def now_millis() -> int:
    """当前 Unix 毫秒。"""
    return time.time_ns() // 1_000_000


def _ordered_uuid(millis: int, version: int) -> str:
    ms = max(millis, 0) & _TIMESTAMP_MAX
    tail = bytearray(os.urandom(10))
    tail[0] = (tail[0] & _VERSION_MASK) | (version << 4)
    tail[2] = (tail[2] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=ms.to_bytes(6, "big") + bytes(tail)))


def uuid7_at(millis: int) -> str:
    """生成指定毫秒时间的 UUIDv7 文本。"""
    return _ordered_uuid(millis, 7)


def uuid7() -> str:
    """生成当前时间的 UUIDv7 文本。"""
    return uuid7_at(now_millis())


def uuid6_at(millis: int) -> str:
    """生成指定毫秒时间的 UUIDv6 文本。"""
    return _ordered_uuid(millis, 6)


def uuid6() -> str:
    """生成当前时间的 UUIDv6 文本。"""
    return uuid6_at(now_millis())


def uuid_less(left: str, right: str) -> bool:
    """按 16 字节大端序比较：文本小写形式下等价于字符串字典序。"""
    return uuid.UUID(left).bytes < uuid.UUID(right).bytes


def normalize_uuid(text: str) -> str | None:
    """解析 36 字符带连字符或 32 字符紧凑 UUID；非法返回 None。"""
    compact = text.replace("-", "")
    if len(compact) != 32:
        return None
    try:
        return str(uuid.UUID(hex=compact))
    except ValueError:
        return None


def next_after(text: str) -> str:
    """同一时间戳内的严格后继：只递增 74 位随机尾部，保留版本/变体位。

    尾部全满时把时间字段 +1ms 并清零尾部，结果仍然严格大于入参。
    """
    data = bytearray(uuid.UUID(text).bytes)
    for index in range(15, 8, -1):
        data[index] = (data[index] + 1) & 0xFF
        if data[index] != 0:
            return str(uuid.UUID(bytes=bytes(data)))
    low6 = data[8] & 0x3F
    if low6 < 0x3F:
        data[8] = 0x80 | (low6 + 1)
        return str(uuid.UUID(bytes=bytes(data)))
    data[8] = 0x80
    data[7] = (data[7] + 1) & 0xFF
    if data[7] != 0:
        return str(uuid.UUID(bytes=bytes(data)))
    low4 = data[6] & _VERSION_MASK
    if low4 < 0x0F:
        data[6] = (data[6] & 0xF0) | (low4 + 1)
        return str(uuid.UUID(bytes=bytes(data)))
    millis = (int.from_bytes(data[0:6], "big") + 1) & _TIMESTAMP_MAX
    data[0:6] = millis.to_bytes(6, "big")
    data[6] &= 0xF0
    data[7] = 0
    data[8] = 0x80
    data[9:16] = b"\x00" * 7
    return str(uuid.UUID(bytes=bytes(data)))
