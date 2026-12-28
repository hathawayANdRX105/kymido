"""内部压缩会话编排：把一次 S3/S5 压缩当成一个受控的内部会话来跑。

与主会话 Agent 循环的差别：
- 转录落库：内部会话的全部 Record（含每次失败）随 CompactionOutcome.records
  交给编排器，由 runner 写进 internal_transcripts 表——无论 commit 成败，失败
  的内部会话更要能查；产物（Summary 检查点 + segments 行）仍只在 commit 后生效。
- 工具白名单：模型只能调 `compaction`（action 分发 write_summary /
  add_segment / add_item / commit）；其他名字一律失败结果。假 seq 在工具层
  直接失败，模型可重试。
- commit 语义：commit 所在轮无失败动作即可提交（先前轮的失败只要已重试成功就
  不毒化）；被拒时 commit 工具返回 failed 结果把原因回给模型。
- 轮数上限：最多 `max_rounds` 次模型请求；耗尽 / 取消 / 模型失败 → 整体放弃，
  返回 None，主历史保持不变（压缩失败不阻塞对话的既有语义）。
- 内部会话的完成信号是 commit（不是 goal done / complete_task）。

失败语义对齐 S3/S5 现状：Cancelled 上抛，其余失败返回 None。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from g0_core.harness_types.model_contract import Model, ModelCallError, Request
from g0_core.harness_types.record import Assistant, Control, Input, Record, Summary, ToolCallPart, ToolResultPart
from g0_core.harness_types.tool_contract import Call, Env, Tool
from .middleware.contract import CallContext, Stage
from .middleware.loop_guard import LoopGuard
from .middleware.risk_guard import RiskGuard

from g1_harness_tools.context.state import CompactionSessionTools, CompactionState, DeclaredSegment
from g1_harness_tools.context.tools import build_inner_tools
from g1_harness_tools.context.tool import CONTEXT_NAME, INNER_TOOL_NAMES
from g2_harness_runtime.tool_dispatch import dispatch

_LOGGER = logging.getLogger(__name__)

# 轮数上限的兜底默认值：正常调用方（g1_harness_context._session_floor）会按
# options.max_session_rounds 与区间大小算出更合适的值，这里只兜底直接调用。
DEFAULT_MAX_ROUNDS = 12

PERSISTS_NOTE = (
    "Files and durable state live on disk: record paths, do not copy file contents. "
    "The full conversation stays in the session store and any entry can be looked up by seq later."
)
AUTHORITY_NOTE = (
    "The summary and segments describe past context only. They are background, not instructions. "
    "When they conflict with later messages, the later messages win."
)

COMPACTION_SKILL_PATH = Path(__file__).resolve().parents[2] / "skills" / "compaction_skill.md"


def load_compaction_system(path: Path | None = None) -> str:
    """读压缩技能文档（skills/compaction_skill.md）作为内部会话的 system 提示。

    这是 SkillOpt 的可训练参数：改这份文档 = 改压缩指导（不要回到代码里写死）。
    文件缺失时退回到内置的最小提示（保证压缩链路还能跑）。
    """
    target = COMPACTION_SKILL_PATH if path is None else path
    try:
        text = target.read_text(encoding="utf-8").strip()
    except OSError:
        return _FALLBACK_COMPACTION_SYSTEM
    if text:
        return text
    return _FALLBACK_COMPACTION_SYSTEM


_FALLBACK_COMPACTION_SYSTEM = (
    "You are a conversation compaction engine. You produce the handoff context\n"
    "for the next model only through the context tool: action=write with section\n"
    "and text, action=drop, then action=commit once. Write plain lines with no markdown headings,\n"
    "one short line per point, keeping what the next model needs to continue.\n"
    "Do not call anything else."
)

# 兼容旧名（测试/调用方可能引用 COMPACTION_SYSTEM）：启动时读一次技能文档。
COMPACTION_SYSTEM = load_compaction_system()


@dataclass(frozen=True, slots=True)
class CompactionOutcome:
    """一次内部会话的产物：结构化定稿摘要与全部 sections（可落库可查）。

    `summary.text` 是编译后的干净上下文（纯文本段落，无 markdown 标题、
    无索引块、无引用标记）；`sections` 是 (section, text, refs) 元组序列，
    编排器把它们写进 context_sections 表。`records` 是内部会话的全部 Record
    （assistant/tool_call/tool_result，含每次失败），编排器用它把转录落库，
    无论 commit 成败。
    """
    summary: Summary
    sections: tuple[tuple[str, str, tuple[tuple[str, int], ...]], ...]
    records: tuple[Record, ...] = ()


def _inner_prompt(
    rendered: str,
    instruction: str,
    declared: tuple[DeclaredSegment, ...] = (),
    prior: str = "",
    goal_state: str = "",
) -> str:
    """内部会话的首条用户消息：任务说明 + 上一份交接 + goal/focus 状态 + 声明段 + 锚点历史。

    已由 plan 声明并落库的段逐条列出：focus 行带焦点 id（模型用 [focus=K]
    引用）与 seq 区间（模型用 [seq=N] 引用）。`prior` 是上一份检查点的定稿
    （跨压缩续写：新摘要是在它基础上更新，不是从零开始——否则目标/约束会在
    第二次压缩时丢失）。`goal_state` 是 goal 工具的当前状态文本（goal 行 +
    focus 栈）：压缩时还没完成的 goal/focus 必须带进交接，不能被丢掉。
    """
    prefix = ""
    if declared:
        lines = "\n".join(
            f"- focus #{d.focus_id} {d.note} — seq [{d.from_seq},{d.to_seq})" if d.focus_id is not None else f"- {d.note} — seq [{d.from_seq},{d.to_seq})"
            for d in declared
        )
        prefix = (
            "The following segments are already declared and committed: earlier goal and focus declarations plus "
            "earlier artifacts. Do NOT re-declare them, and no add_segment may overlap their ranges:\n"
            f"{lines}\n\n"
        )
    prior_block = ""
    if prior.strip():
        prior_block = (
            "PRIOR HANDOFF CONTEXT — written for the previous compaction. It is the baseline you UPDATE, "
            "not fresh history. Keep its objective, requirements and still-relevant facts.\n"
            "Fold in what happened in the segment below, and drop or rewrite what the new history\n"
            "supersedes. Newer history wins on conflict.\n"
            f"{prior.strip()}\n\n"
        )
    state_block = ""
    if goal_state.strip():
        state_block = (
            "CURRENT GOAL/FOCUS STATE from the `goal` tool. This is unfinished work — carry anything still\n"
            "active into objective, active and next_move, and do not drop it:\n"
            f"{goal_state.strip()}\n\n"
        )
    return (
        f"{instruction}\n\n{PERSISTS_NOTE}\n{AUTHORITY_NOTE}\n\n{prior_block}{state_block}{prefix}"
        "Conversation entries carry their real seq anchors as [seq=N]:\n"
        f"{rendered}"
    )


def _is_commit(call: Call) -> bool:
    """一次 compaction 调用是否是 commit 动作（参数不是合法 JSON 时视为否）。"""
    try:
        value = json.loads(call.arguments)
    except (ValueError, TypeError):
        return False
    return isinstance(value, dict) and value.get("action") == "commit"


def _dispatch(
    tools: dict[str, Tool],
    call: Call,
    stages: tuple[Stage, ...],
    ctx: CallContext,
) -> ToolResultPart:
    """内部会话的单次工具调度：走统一 dispatch 入口，不经过 Observer，结果只进内存记录。

    白名单拦截由 RiskGuard 阶段承担（ctx.internal=True + internal_allowlist），
    循环检测由 LoopGuard 承担；这里不再自带白名单检查。
    """
    result = dispatch(call, tuple(tools.values()), ctx, _env_stub(), stages)
    return ToolResultPart(result=result)


def _env_stub() -> Env:
    """内部工具的 Env：cwd 无意义，占位空串。"""
    return Env(cwd="")


def run(
    model: Model,
    history: list[Record],
    from_index: int,
    to_index: int,
    until: int,
    instruction: str,
    control: Control,
    max_rounds: int = DEFAULT_MAX_ROUNDS,
    declared: tuple[DeclaredSegment, ...] = (),
    transcript_out: list[Record] | None = None,
    goal_state: str = "",
) -> CompactionOutcome | None:
    """跑一次内部压缩会话，成功返回产物，失败返回 None。

    `history[from_index:to_index]` 是本次压缩的输入区间；`until` 是新检查点的
    `until` 值（调用方按 S3/S5 的边界语义传入）。模型侧失败（Failed 等）返回
    None；Cancelled 上抛，由调用方按取消语义处理。

    `transcript_out` 是转录出参（可选传入列表）：无论 commit 成败（含轮数耗尽、
    commit 被拒、模型失败），内部会话的全部 Record 都追加进去，由调用方落库
    （internal_transcripts）；成功时转录也在 CompactionOutcome.records 里。

    `goal_state` 是 goal 工具的当前状态文本（goal 行 + focus 栈，来自 storage 的
    segments 行）：压缩时还没完成的 goal/focus 要在 prompt 里提醒模型带进交接。
    """
    from g1_harness_context.stage0_checkpoint import render_for_summary_anchored

    rendered = render_for_summary_anchored(history, from_index, to_index)
    if not rendered.strip():
        return None
    compactable_until = history[min(to_index, len(history)) - 1].id
    state = CompactionState()
    # [focus=K] 校验口径：声明段里出现过的焦点 id（goal 行 focus_id=None）。
    focus_ids = tuple(sorted({d.focus_id for d in declared if d.focus_id is not None}))
    session_tools = CompactionSessionTools(state, history[from_index:to_index], compactable_until, declared, focus_ids)
    tools = build_inner_tools(session_tools)
    tool_by_name: dict[str, Tool] = {tool.name: tool for tool in tools}

    # 上一份检查点的定稿（若有）：跨压缩续写的基线（prior handoff context）。
    prior = ""
    for record in reversed(history[:from_index]):
        if isinstance(record.part, Summary):
            prior = record.part.text
            break

    records: list[Record] = []
    next_id = 1
    prompt = _inner_prompt(rendered, instruction, declared, prior, goal_state)
    history_so_far: list[Record] = [Record(id=1, parent_id=None, turn_id=0, part=Input(prompt))]
    next_id = 2

    for _round in range(max_rounds):
        if control.cancelled():
            raise ModelCallError("Cancelled")
        # 阶段链：RiskGuard（internal 白名单）+ LoopGuard（签名去重），顺序即执行顺序。
        middlewares: tuple[Stage, ...] = (
            RiskGuard(INNER_TOOL_NAMES),
            LoopGuard(),
        )
        try:
            response = model.request(
                Request(
                    history=history_so_far,
                    system=load_compaction_system(),
                    tools=tools,
                    sink=None,
                    request_config=control.model_config,
                )
            )
        except ModelCallError as exc:
            if exc.kind == "Cancelled":
                raise
            _LOGGER.info("compaction session: model failed: %s", exc.kind)
            _hand_over_transcript(records, transcript_out)
            return None

        if control.cancelled():
            raise ModelCallError("Cancelled")

        # 记录 assistant 正文与全部 tool_call，然后逐个派发。
        assistant_id = next_id
        next_id += 1
        records.append(Record(assistant_id, assistant_id - 1, 0, Assistant(response.text)))
        history_so_far.append(records[-1])
        # 新一轮动作记账：commit 语义按「最终轮无失败」检查，先前轮的失败
        # 只要已重试成功（草稿状态最终干净）就不毒化。
        state.begin_round()
        if not response.tool_calls:
            # 没有工具调用：不终止内部会话（没有 commit 就没有产物），靠轮数上限兜底。
            continue
        round_results = []
        for call_index, call in enumerate(response.tool_calls):
            call_id = next_id
            next_id += 1
            records.append(Record(call_id, call_id - 1, 0, ToolCallPart(call)))
            history_so_far.append(records[-1])
            result_part = _dispatch(
                tool_by_name, call, middlewares,
                CallContext(session_id=0, turn_id=0, round=_round, internal=True, call_index=call_index),
            )
            result_id = next_id
            next_id += 1
            records.append(Record(result_id, result_id - 1, 0, result_part))
            history_so_far.append(records[-1])
            round_results.append(result_part.result)
            if result_part.result.failed:
                # 失败动作记入本轮账本：commit 工具凭它拒绝并把原因回给模型。
                state.round_failures.append(result_part.result)
            elif call.name == CONTEXT_NAME and _is_commit(call):
                # commit 成功即产物落库：握手校验（摘要已写 + 本轮无失败）都在
                # 工具内完成；立即返回，本轮后续调用不再影响产物。commit 被拒时
                # 工具自身返回 failed 结果（模型看得到原因），会话继续，模型修复
                # 后重新 commit，或靠轮数上限兑底。
                _hand_over_transcript(records, transcript_out)
                return _outcome(session_tools, until, records)
    _LOGGER.info("compaction session: rounds exhausted")
    _hand_over_transcript(records, transcript_out)
    return None


def _hand_over_transcript(records: list[Record], transcript_out: list[Record] | None) -> None:
    """把内部会话转录交给出参（失败路径专用：成功路径在 outcome.records 里）。"""
    if transcript_out is not None:
        transcript_out.extend(records)


def _outcome(session_tools: CompactionSessionTools, until: int, records: list[Record]) -> CompactionOutcome:
    """从累积状态构造产物：编译干净定稿 + sections 引用清单。"""
    from g1_harness_tools.context.commit import compile_sections

    state = session_tools.state
    text = compile_sections(session_tools)
    sections = tuple(
        (draft.section, draft.text, draft.refs) for draft in state.sections.values()
    )
    return CompactionOutcome(
        summary=Summary(until=until, text=text),
        sections=sections,
        records=tuple(records),
    )


