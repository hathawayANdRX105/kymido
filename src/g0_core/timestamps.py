"""UTC 时间戳文本的校验、解析与格式化。"""

from __future__ import annotations

from datetime import UTC, datetime

_TIMESTAMP_FMT = "%Y-%m-%dT%H:%M:%SZ"


def valid_timestamp(text: str) -> bool:
    """校验 `YYYY-MM-DDThh:mm:ssZ` 时间戳文本。"""
    if len(text) != 20:
        return False
    if text[4] != "-" or text[7] != "-" or text[10] != "T" or text[13] != ":" or text[16] != ":" or text[19] != "Z":
        return False
    for i in (0, 1, 2, 3, 5, 6, 8, 9, 11, 12, 14, 15, 17, 18):
        if not text[i].isdigit():
            return False
    month = int(text[5:7])
    day = int(text[8:10])
    hour = int(text[11:13])
    minute = int(text[14:16])
    second = int(text[17:19])
    return 1 <= month <= 12 and 1 <= day <= 31 and hour < 24 and minute < 60 and second <= 60


def now_timestamp() -> str:
    """当前 UTC 时刻的时间戳文本。"""
    return format_timestamp(int(datetime.now(UTC).timestamp()))


def add_seconds(text: str, seconds: int) -> str:
    """时间戳文本加秒数。"""
    return format_timestamp(parse_timestamp(text) + seconds)


def parse_timestamp(text: str) -> int:
    """时间戳文本转 UTC 秒；格式非法或 1970 前报错（ValueError）。"""
    if not valid_timestamp(text):
        raise ValueError("invalid timestamp")
    year = int(text[0:4])
    if year < 1970:
        raise ValueError("invalid timestamp")
    # 拒绝 2 月 30 日等：datetime 构造会校验
    dt = datetime(year, int(text[5:7]), int(text[8:10]), int(text[11:13]), int(text[14:16]), int(text[17:19]), tzinfo=UTC)
    return int(dt.timestamp())


def format_timestamp(seconds: int) -> str:
    """UTC 秒转 `YYYY-MM-DDThh:mm:ssZ` 文本。"""
    return datetime.fromtimestamp(seconds, UTC).strftime(_TIMESTAMP_FMT)


def now_iso() -> str:
    """当前 UTC 时刻的毫秒精度 ISO 文本（created_at / updated_at 列的格式）。"""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
