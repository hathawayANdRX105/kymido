"""上下文压缩编排：只做阶梯编排与对外重导出。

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
from g0_core.harness_types.prompt_contract import PromptCatalog

from . import stage0_budget, stage0_checkpoint, stage0_view
from .stage0_budget import estimate_tokens, required_stages, view_plan, visible_ratio
from .stage0_checkpoint import cut_for_tokens, last_summary, visible_start  # noqa: F401 - 经本模块 re-export
from .stage0_view import add_summary_prefix, summary_boundary, view_tool_result
from .stage3_microcompact import summarize
from .stage4_context_collapse import collapse
from .stage5_auto_compact import rewrite

# 内部压缩会话 runner：签名对齐 stage handler，为 None 时走旧路径。
# g2_harness_runtime 的编排器在可用时注入。
SessionRunner = Callable[..., "Summary | None"]


def _ratio_with_incoming(history: Sequence[Record], incoming_tokens: int, options: Options) -> float:
    """窗口占比：可见历史 + 待发送 input 的 token 估算 / 窗口大小；窗口为 0 时 0。"""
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
    session_runner: SessionRunner | None = None,
    prompts: PromptCatalog | None = None,
) -> bool:
    """turn 边界调用：按窗口占比逐级升级 S3→S4→S5，写入检查点。

    `append(turn_id, Part)` 由调用方传入（Agent 的 append），压缩模块不拥有历史。
    阶梯语义：用 `required_stages` 把当前占比映射成阶段序列，按序执行；每成功
    写入一条检查点就重估占比并重新取序列，跌破阈值的更高阶段自然跳过。

    `session_runner` 非空时，S3/S5 改走内部压缩会话（模型通过白名单工具写结构化
    产物，commit 握手后才产出 Summary；segments 落库由 runner 负责）；为 None 时
    走单发 prompt 的旧路径。

    写入顺序：检查点追加到当前 turn 的 records 里；多条检查点叠加时以最后一条
    为准（`last_summary`），`until` 单调递增。

    失败语义：返回是否写入过检查点。取消（Cancelled）上抛；其余模型错误按
    None 跳过，压缩失败不阻塞对话。
    """
    compacted = False
    ratio = _ratio_with_incoming(history, incoming_tokens, options)
    for _ in range(len(Stage)):
        summary = _compact_round(model, history, turn_id, options, control, ratio, session_runner, prompts)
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
    session_runner: SessionRunner | None = None,
    prompts: PromptCatalog | None = None,
) -> Summary | None:
    """按当前占比执行一轮阶梯：返回第一条成功写入的检查点，全部失败返回 None。

    S1/S2 是发送视图（由 append_history 组装消息时执行），这一轮只跑 S3→S5。
    """
    for stage in required_stages(ratio, options.thresholds):
        handler = _STAGE_HANDLERS.get(stage)
        if handler is None:
            continue  # S1/S2 不在这里执行
        summary = handler(model, history, options, control, session_runner, prompts)
        if summary is not None:
            return summary
    return None


def _session_floor(entries: int) -> int:
    """内部会话轮数的自适应下限：max(默认, 区间条目数 // 64)。

    区间越长，摘要 + 分段 + 条目 + commit 的握手轮数越多；线性除数保证长区间
    不会被默认上限卡死。与 Options.max_session_rounds 的注释同一取舍：超限即
    放弃、保原历史，所以下限宁高勿低。
    """
    return max(12, entries // 64)


def _maybe_summarize(model: Model, history: Sequence[Record], options: Options, control: Control, session_runner: SessionRunner | None = None, prompts: PromptCatalog | None = None) -> Summary | None:
    """S3：把较早片段摘要成检查点；模型失败返回 None，取消上抛。"""
    from . import stage0_checkpoint as _checkpoint

    cut = _checkpoint.cut_for_turns(history, options.keep_tail_turns)
    if session_runner is not None:
        # 内部会话路径：范围 [visible, cut)，until = cut 前最后一条记录 id；
        # 轮数上限按区间条目数自适应（见 _session_floor）。
        from_index = visible_start(history)
        if cut is None or cut <= from_index:
            return None
        max_rounds = max(options.max_session_rounds, _session_floor(cut - from_index))
        return session_runner(model, history, from_index, cut, history[cut - 1].id, _required(prompts).text("compaction/session_summarize"), control, max_rounds=max_rounds)
    try:
        return summarize(model, history, options.keep_tail_turns, control, prompts=_required(prompts))
    except ModelCallError as exc:
        if exc.kind == "Cancelled":
            raise
        return None


def _maybe_collapse(_model: Model, history: Sequence[Record], _options: Options, _control: Control, _session_runner: SessionRunner | None = None, _prompts: PromptCatalog | None = None) -> Summary | None:
    """S4：文件读取折叠成清单（零模型）。"""
    return collapse(history)


def _maybe_rewrite(model: Model, history: Sequence[Record], options: Options, control: Control, session_runner: SessionRunner | None = None, prompts: PromptCatalog | None = None) -> Summary | None:
    """S5：整体重写成交接摘要；模型失败返回 None，取消上抛。"""
    if session_runner is not None:
        from_index = visible_start(history)
        if from_index >= len(history):
            return None
        max_rounds = max(options.max_session_rounds, _session_floor(len(history) - from_index))
        return session_runner(model, history, from_index, len(history), history[-1].id, _required(prompts).text("compaction/session_rewrite"), control, max_rounds=max_rounds)
    try:
        return rewrite(model, history, control, prompts=_required(prompts))
    except ModelCallError as exc:
        if exc.kind == "Cancelled":
            raise
        return None





def _required(prompts: PromptCatalog | None) -> PromptCatalog:
    """取调用方注入的提示目录；缺省是代码 bug（压缩必然要写提示文本）。"""
    if prompts is None:
        raise TypeError("compact_if_needed/compact_in_turn require prompts=<PromptCatalog>")
    return prompts


StageHandler = Callable[..., "Summary | None"]

# 阶段表：S1/S2 是发送视图，不在这里执行；新增阶段只需加一项。
# 统一签名：handler(model, history, options, control, session_runner)，不用时以 _ 开头。
_STAGE_HANDLERS: dict[Stage, StageHandler] = {
    Stage.MICROCOMPACT: _maybe_summarize,
    Stage.CONTEXT_COLLAPSE: _maybe_collapse,
    Stage.AUTO_COMPACT: _maybe_rewrite,
}


def compact_in_turn(
    model: Model,
    history: Sequence[Record],
    turn_id: int,
    options: Options,
    control: Control,
    append: Callable[[int, Part], None],
    session_runner: SessionRunner | None = None,
    prompts: PromptCatalog | None = None,
) -> bool:
    """turn 内压缩：长任务在同一个 turn 里反复调工具，不能等下一个 turn。

    与 compact_if_needed 同一条阈值阶梯（S3→S4→S5），区别只在切点：不进摘要的
    尾部按 token 算（`in_turn_keep_tokens`，0 时取 window_tokens // 4），从可见
    末尾往回累到上限，切点可以落在当前 turn 内部。返回是否写入过检查点。
    """
    if options.window_tokens == 0:
        return False
    # 刚压缩过就别压：最后一个检查点之后还没有新的工具结果 = 没有新工作，
    # 避免一次压缩后仍超阈值时每个模型轮都重试一遍。
    if not _has_tool_result_after_last_summary(history):
        return False
    ratio = visible_ratio(history, options)
    if not required_stages(ratio, options.thresholds):
        return False
    keep_tokens = options.in_turn_keep_tokens or max(1, options.window_tokens // 4)
    cut = cut_for_tokens(history, keep_tokens)
    if cut is None:
        return False
    from_index = visible_start(history)
    if cut <= from_index:
        return False
    if session_runner is not None:
        max_rounds = max(options.max_session_rounds, _session_floor(cut - from_index))
        summary = session_runner(
            model, history, from_index, cut, history[cut - 1].id,
            _required(prompts).text("compaction/session_summarize"), control, max_rounds=max_rounds,
        )
    else:
        summary = _single_shot(model, history, from_index, cut, control, prompts=_required(prompts))
    if summary is None:
        return False
    append(turn_id, summary)
    return True


def _has_tool_result_after_last_summary(history: Sequence[Record]) -> bool:
    """最后一个检查点之后是否出现过工具结果（turn 内压缩的触发前提）。"""
    from g0_core.harness_types.record import ToolResultPart

    for record in reversed(history):
        if isinstance(record.part, Summary):
            return False
        if isinstance(record.part, ToolResultPart):
            return True
    return True


def _single_shot(model: Model, history: Sequence[Record], from_index: int, cut: int, control: Control, *, prompts: PromptCatalog) -> Summary | None:
    """无内部会话时的兜底：单发摘要请求（旧路径的切点版，S3 语义）。"""
    from g0_core.harness_types.model_contract import Request
    from g0_core.harness_types.record import Input

    rendered = stage0_checkpoint.render_for_summary(history, from_index, cut)
    if not rendered.strip():
        return None
    instruction = prompts.text("compaction/session_summarize")
    prompt = f"{instruction}\n\nConversation segment:\n{rendered}"
    single = [Record(id=1, parent_id=None, turn_id=0, part=Input(prompt))]
    try:
        response = model.request(Request(history=single, system=prompts.text("compaction/stage3_system"), tools=(), sink=None, request_config=control.model_config))
    except ModelCallError as exc:
        if exc.kind == "Cancelled":
            raise
        return None
    text = (response.text or "").strip(" \t\r\n")
    if not text:
        return None
    return Summary(until=history[cut - 1].id, text=text)
