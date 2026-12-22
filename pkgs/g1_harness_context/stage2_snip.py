"""Stage 2: Snip（>70%）——过期文件读取只留 path + hash。

纯发送视图：tool_result 的内容替换成一行 stub。路径从先前的 `tool_call`
参数反查；hash 用 records 里仍保留的全文现算，不依赖工具执行期记录。
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from g0_core.harness_types.record import Record, ToolCallPart, ToolResultPart
from g0_core.harness_types.tool_contract import Call as ToolCall

from . import stage0_checkpoint as checkpoint

# 只 snip 超过此长度的输出（太短没有收益）。
MIN_CHARS = 2_000


def _find_call(history: Sequence[Record], call_id: str) -> ToolCall | None:
    """在给定历史里按 call_id 找最近的 tool_call 记录。"""
    for record in reversed(history):
        match record.part:
            case ToolCallPart(call) if call.id == call_id:
                return call
            case _:
                continue
    return None


def stub(history: Sequence[Record], result_index: int) -> str | None:
    """生成单行 stub；不适用（非 read / 参数缺 path / 输出不够长）返回 None。

    规则边界：
    - 只处理 `read` 且 `failed == False`：grep/bash 的输出留在 S1 预算里裁剪；
    - 输出不超过 `MIN_CHARS` 不处理（stub 本身也有成本）；
    - `call_id -> tool_call` 只在结果之前的历史里反查，找不到就放弃；
    - hash 取全文 blake2b 前 8 字节，让模型能判断「读过的内容是否变过」。
    """
    if result_index >= len(history):
        return None
    match history[result_index].part:
        case ToolResultPart(result) if not result.failed:
            output_bytes = result.output.encode("utf-8")
            if len(output_bytes) <= MIN_CHARS:
                return None
            call = _find_call(history[:result_index], result.call_id)
            if call is None or call.name != "read":
                return None
            path = checkpoint.read_path(call.arguments)
            if path is None:
                return None
            digest = hashlib.blake2b(output_bytes, digest_size=8).hexdigest()
            return f"[snipped read: path={path}, bytes={len(output_bytes)}, hash={digest}]"
        case _:
            return None
