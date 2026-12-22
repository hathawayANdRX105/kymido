"""Stage 5: AutoCompact（>95%）——主模型整体重写对话。

最后一搏：把当前检查点之后的全部历史交给主模型改写成一份交接文档；
不留尾部原文（与 S3 的差别）。失败返回 None，由调用方决定是否接受失败。
"""

from __future__ import annotations

from collections.abc import Sequence

from g0_core.harness_types.model_contract import Model, ModelCallError, Request
from g0_core.harness_types.record import Control, Input, Record, Summary

from . import stage0_checkpoint as checkpoint

REWRITE_SYSTEM = "You are performing a context checkpoint compaction."

_INSTRUCTION = (
    "Create a handoff summary for another model that will resume the task. "
    "Cover: current progress and key decisions; important context and constraints; "
    "what remains to be done; critical data or references. Be concise and structured."
)


def rewrite(model: Model, history: Sequence[Record], control: Control) -> Summary | None:
    """把可见历史整体重写入一份检查点；没有可见内容或调用失败返回 None。"""
    from_index = checkpoint.visible_start(history)
    to_index = len(history)
    if from_index >= to_index:
        return None

    rendered = checkpoint.render_for_summary(history, from_index, to_index)
    prompt = f"{_INSTRUCTION}\n\nConversation:\n{rendered}"

    single = [Record(id=1, parent_id=None, turn_id=0, part=Input(prompt))]
    try:
        response = model.request(
            Request(
                history=single,
                system=REWRITE_SYSTEM,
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
    return Summary(until=history[to_index - 1].id, text=text)
