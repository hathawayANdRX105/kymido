"""上下文压缩模块入口：只做阶梯编排与对外重导出。

分层（五阶段压缩）：
- stage0_budget        策略层：Options/Thresholds、token 估算、占比、阶段判定
- stage0_checkpoint    数据层：检查点边界、turn 切点、历史渲染
- stage0_view          视图层：摘要消息前缀、S1/S2 发送改写入口
- stage1_budget_reduce 阶段 1：裁剪冗余工具结果（发送视图）
- stage2_snip          阶段 2：文件读取只留 path+hash（发送视图）
- stage3_microcompact  阶段 3：较早片段摘要成检查点
- stage4_context_collapse 阶段 4：文件读取折叠成清单（零模型）
- stage5_auto_compact  阶段 5：整体重写成交接摘要

不变量：records 永远 append-only 全量保留；S1/S2 只改发送文本，
S3~S5 只追加检查点记录（Summary），不删除任何历史。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from g0_core.harness_types.context_options import Options, Stage, Thresholds, ViewPlan
from g0_core.harness_types.model_contract import Model, ModelCallError
from g0_core.harness_types.record import Control, Part, Record, Summary

from . import stage0_budget, stage0_checkpoint, stage0_view
from .stage0_budget import estimate_tokens, required_stages, view_plan, visible_ratio
from .stage0_checkpoint import last_summary, visible_start
from .stage0_view import add_summary_prefix, summary_boundary, view_tool_result
from .stage3_microcompact import summarize
from .stage4_context_collapse import collapse
from .stage5_auto_compact import rewrite


def _ratio_with_incoming(history: Sequence[Record], incoming_tokens: int, options: Options) -> float:
    if options.window_tokens == 0:
        return 0.0
    used = stage0_budget.estimate_visible_tokens(history) + incoming_tokens
    return used / options.window_tokens


def compact_if_needed(
    model: Model,
    history: Sequence[Record],
    turn_id: int,
    incoming_tokens: int,
    options: Options,
    control: Control,
    append: Callable[[int, Part], None],
) -> bool:
    """turn 边界调用：按窗口占比逐级升级 S3→S4→S5，写入检查点。

    `append(turn_id, Part)` 由调用方传入（Agent 的 append），压缩模块不拥有历史。
    阶梯语义：用 `required_stages` 把当前占比映射成阶段序列，按序执行；每成功
    写入一条检查点就重估占比并重新取序列，跌破阈值的更高阶段自然跳过。

    写入顺序：检查点追加到当前 turn 的 records 里；多条检查点叠加时以最后一条
    为准（`last_summary`），`until` 单调递增。

    失败语义：返回是否写入过检查点。取消（Cancelled）上抛；其余模型错误按
    None 跳过，压缩失败不阻塞对话。
    """
    compacted = False
    ratio = _ratio_with_incoming(history, incoming_tokens, options)
    for _ in range(len(Stage)):
        summary = _compact_round(model, history, turn_id, options, control, ratio)
        if summary is None:
            break
        append(turn_id, summary)
        compacted = True
        new_ratio = _ratio_with_incoming(history, incoming_tokens, options)
        if new_ratio >= ratio:
            break
        ratio = new_ratio
    return compacted


def _compact_round(
    model: Model,
    history: Sequence[Record],
    turn_id: int,
    options: Options,
    control: Control,
    ratio: float,
) -> Summary | None:
    """按当前占比执行一轮阶梯：返回第一条成功写入的检查点，全部失败返回 None。

    S1/S2 是发送视图（由 append_history 组装消息时执行），这一轮只跑 S3→S5。
    """
    for stage in required_stages(ratio, options.thresholds):
        handler = _STAGE_HANDLERS.get(stage)
        if handler is None:
            continue  # S1/S2 不在这里执行
        summary = handler(model, history, options, control)
        if summary is not None:
            return summary
    return None


def _maybe_summarize(model: Model, history: Sequence[Record], options: Options, control: Control) -> Summary | None:
    """S3：把较早片段摘要成检查点；模型失败返回 None，取消上抛。"""
    try:
        return summarize(model, history, options.keep_tail_turns, control)
    except ModelCallError as exc:
        if exc.kind == "Cancelled":
            raise
        return None


def _maybe_collapse(_model: Model, history: Sequence[Record], _options: Options, _control: Control) -> Summary | None:
    """S4：文件读取折叠成清单（零模型）。"""
    return collapse(history)


def _maybe_rewrite(model: Model, history: Sequence[Record], _options: Options, control: Control) -> Summary | None:
    """S5：整体重写成交接摘要；模型失败返回 None，取消上抛。"""
    try:
        return rewrite(model, history, control)
    except ModelCallError as exc:
        if exc.kind == "Cancelled":
            raise
        return None


StageHandler = Callable[[Model, Sequence[Record], Options, Control], Summary | None]

# 阶段表：S1/S2 是发送视图，不在这里执行；新增阶段只需加一项。
_STAGE_HANDLERS: dict[Stage, StageHandler] = {
    Stage.MICROCOMPACT: _maybe_summarize,
    Stage.CONTEXT_COLLAPSE: _maybe_collapse,
    Stage.AUTO_COMPACT: _maybe_rewrite,
}
