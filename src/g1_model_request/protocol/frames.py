"""SSE 帧的统一解析：各协议 codec 共用 `data:` 行的剥离规则。"""

from __future__ import annotations


def sse_data(line: bytes) -> str | None:
    """从一行 SSE 取出 `data:` 后的载荷。

    空行、SSE 注释（以 `:` 开头）与 `event:` / `id:` / `retry:` 等非数据行返回 None。
    """
    text = line.decode("utf-8", "replace").strip()
    if not text or text.startswith(":") or not text.startswith("data:"):
        return None
    return text[len("data:") :].strip()
