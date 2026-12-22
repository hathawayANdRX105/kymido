"""Stage 3: Microcompact（>80%）——较早片段摘要成检查点。

保留最近 `keep_tail_turns` 个 turn 原文，之前的可见记录交给模型摘要，
产出 `Summary` 记录。失败时返回 None（保留原历史，不写半截检查点）。
"""

from __future__ import annotations

from collections.abc import Sequence

from g0_core.harness_types.model_contract import Model, ModelCallError, Request
from g0_core.harness_types.record import Control, Input, Record, Summary

from . import stage0_checkpoint as checkpoint

SUMMARIZE_SYSTEM = "You are a conversation summarization engine."


def is_summary(record: Record) -> bool:
    """该记录是否是压缩检查点（Summary）。"""
    match record.part:
        case Summary():
            return True
        case _:
            return False

_INSTRUCTION = (
    "Summarize the conversation segment above for another model that will continue the task. "
    "Keep the user's requests, key decisions, relevant file paths, errors and fixes, and remaining work. "
    "Preserve concrete identifiers, names, numbers and values verbatim. "
    "Be concise and factual."
)


def summarize(
    model: Model,
    history: Sequence[Record],
    keep_tail_turns: int,
    control: Control,
) -> Summary | None:
    """对较早片段做摘要；没有可压缩内容或摘要失败返回 None。

    失败语义：模型 `Failed`（上游 4xx/5xx、超时）→ None，调用方保留原历史；
    `Cancelled` 等上抛，由 Agent 决定终止 turn 还是记录错误。
    """
    cut = checkpoint.cut_for_turns(history, keep_tail_turns)
    if cut is None:
        return None
    from_index = checkpoint.visible_start(history)
    if cut <= from_index:
        return None

    rendered = checkpoint.render_for_summary(history, from_index, cut)
    previous = checkpoint.last_summary(history)
    previous_in_range = any(is_summary(record) for record in history[from_index:cut])
    if previous is not None and not previous_in_range:
        prompt = f"{_INSTRUCTION}\n\nPrevious summary:\n{previous.text}\n\nConversation segment:\n{rendered}"
    else:
        prompt = f"{_INSTRUCTION}\n\nConversation segment:\n{rendered}"

    single = [Record(id=1, parent_id=None, turn_id=0, part=Input(prompt))]
    try:
        response = model.request(
            Request(
                history=single,
                system=SUMMARIZE_SYSTEM,
                tools=(),
                sink=None,
                request_config=control.model_config,
            )
        )
    except ModelCallError as exc:
        match exc.kind:
            case "Failed":
                return None
            case _:
                raise

    text = response.text.strip(" \t\r\n")
    if not text:
        return None
    return Summary(until=history[cut - 1].id, text=text)
