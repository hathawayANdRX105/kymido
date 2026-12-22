"""跨业务共享的纯值工具。

| 区段 | 职责 |
|---|---|
| json   | JSON 解析/序列化、字符串数组、对象递归合并 |
| time   | UTC 时间戳校验、解析、格式化与秒偏移 |
| secret | 密钥掩码、随机十六进制、SHA-256 摘要 |
| row    | 可空列投影（REAL/BOOL）与币种代码规范化 |
| text   | 切片成员判断 |
"""

from __future__ import annotations

import hashlib
import json as _json
import secrets as _secrets
from datetime import UTC, datetime
from typing import Any

# ── json ────────────────────────────────────────────────────────────────


def as_dict(value: Any) -> dict[str, Any]:
    """JSON 值当对象读：非 dict 返回空对象。"""
    if isinstance(value, dict):
        return value
    return {}


def as_list(value: Any) -> list[Any]:
    """JSON 值当数组读：非 list 返回空数组。"""
    if isinstance(value, list):
        return value
    return []


def parse_json(text: str) -> Any:
    """解析 JSON 文本；失败抛 ValueError（调用方按需转领域错误）。"""
    return _json.loads(text)


def parse_json_or(text: str, default: Any) -> Any:
    """解析 JSON 文本；畸形文本返回 default（数据库里的不透明 JSON 列用）。"""
    try:
        return _json.loads(text)
    except (ValueError, TypeError):
        return default


def json_text(value: Any) -> str:
    """把 JSON 值编码成紧凑文本（不转义非 ASCII）。"""
    return _json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def string_array_value(value: Any) -> list[str]:
    """把 JSON 数组值读成字符串列表；非字符串元素报错。"""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("invalid json array")
    return list(value)


def string_array(text: str) -> list[str]:
    """解析 JSON 字符串数组文本。"""
    return string_array_value(parse_json(text))


def merge_objects(base: Any, patch: Any) -> dict[str, Any]:
    """递归合并两个 JSON 对象：patch 覆盖 base 的同名键，嵌套对象逐层合并。"""
    match (base, patch):
        case (dict() as base_obj, dict() as patch_obj):
            pass
        case _:
            raise ValueError("invalid settings json")
    merged: dict[str, Any] = dict(base_obj)
    for key, value in patch_obj.items():
        match (merged.get(key), value):
            case (dict() as old_obj, dict() as new_obj):
                merged[key] = merge_objects(old_obj, new_obj)
            case _:
                merged[key] = value
    return merged


# ── time ────────────────────────────────────────────────────────────────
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


# ── secret ──────────────────────────────────────────────────────────────


def mask_secret(secret: str) -> str:
    """密钥掩码：短密钥全星号，长密钥保留头 6 尾 4。"""
    if not secret:
        return ""
    if len(secret) <= 10:
        return "*" * len(secret)
    return f"{secret[:6]}****{secret[-4:]}"


def random_hex(length: int) -> str:
    """生成指定字节数的随机十六进制串（长度为字节数×2）。"""
    if length > 64:
        raise ValueError("key gen failed")
    return _secrets.token_bytes(length).hex()


def sha256_hex(text: str) -> str:
    """字符串的 SHA-256 小写十六进制摘要。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── row ─────────────────────────────────────────────────────────────────


def nullable_real(row: dict[str, Any], name: str) -> float | None:
    """读可空 REAL 列：NULL 返回 None。"""
    value = row.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("wrong type")
    return float(value)


def nullable_bool(row: dict[str, Any], name: str) -> bool | None:
    """读可空 BOOL 列：NULL 返回 None，整数 0/1 转布尔。"""
    value = row.get(name)
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    raise TypeError("wrong type")


def _valid_currency_code(code: str) -> bool:
    if not code or len(code) > 16 or not code[0].isascii() or not code[0].isalpha() or not code[0].isupper():
        return False
    for ch in code[1:]:
        if not ch.isascii() or not (ch.isalnum() or ch == "_") or ch.islower():
            return False
    return True


def normalize_code(raw: str) -> str | None:
    """币种/单位代码：去首尾空白、转大写，拒绝非法格式。"""
    code = raw.strip().upper()
    return code if _valid_currency_code(code) else None


# ── text ────────────────────────────────────────────────────────────────


def contains(items: tuple[str, ...] | list[str], value: str) -> bool:
    """线性查找：value 等于列表任一项时返回 True。"""
    return value in items
