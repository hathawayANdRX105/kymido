"""Stage 1: BudgetReduce（>60%）——裁剪冗余工具结果。

纯发送视图：只改写发给模型的文本，records 不动；当前 turn 由调用方拦截。
超长输出裁成「头部 + 省略标记 + 尾部」，中间部分直接丢弃。
"""

from __future__ import annotations

# 输出不超过此长度就不裁剪。
MIN_CHARS = 2_000
# 保留的头部字符数。
HEAD_CHARS = 1_500
# 保留的尾部字符数。
TAIL_CHARS = 300


def _codepoint_start(text: str, index: int) -> int:
    """把字节下标推进到下一个 UTF-8 字符起点（跳过续字节）。"""
    raw = text.encode("utf-8")
    i = index
    while i < len(raw) and (raw[i] & 0xC0) == 0x80:
        i += 1
    return i


def trimmed(output: str) -> str | None:
    """裁剪单条工具输出；不够长返回 None（调用方用原文）。"""
    raw = output.encode("utf-8")
    if len(raw) <= MIN_CHARS:
        return None
    head_end = _codepoint_start(output, HEAD_CHARS)
    tail_start = _codepoint_start(output, len(raw) - TAIL_CHARS)
    if tail_start <= head_end:
        return None
    head = raw[:head_end].decode("utf-8")
    tail = raw[tail_start:].decode("utf-8")
    return f"{head}\n[... truncated {tail_start - head_end} chars ...]\n{tail}"
