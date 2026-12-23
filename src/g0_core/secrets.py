"""密钥掩码、随机串与摘要。"""

from __future__ import annotations

import hashlib
import secrets as _secrets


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
