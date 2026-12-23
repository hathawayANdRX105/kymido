"""请求体读取与流式响应写出。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from aiohttp import web

from g0_core.core import Code, Error as DomainError


async def read_json(request: web.Request) -> Any:
    """读取并解析 JSON 请求体；非法 JSON 抛 DomainError(bad_request)。"""
    try:
        return await request.json()
    except Exception as exc:  # noqa: BLE001 - 解析失败统一 400
        raise DomainError(Code.BAD_REQUEST, "invalid json body") from exc


async def stream_response(request: web.Request, content_type: str, chunks: AsyncIterator[bytes], status: int = 200) -> web.StreamResponse:
    """逐块写出流式响应（NDJSON / SSE）。"""
    out = web.StreamResponse(status=status, headers={"Content-Type": content_type})
    await out.prepare(request)
    try:
        async for chunk in chunks:
            if chunk:
                await out.write(chunk)
    finally:
        await out.write_eof()
    return out
