"""内部压缩会话的共享状态、引用校验与结构化 section 草稿。

`CompactionState` 是 context 工具共用的累积产物：九个结构化 section（后写
覆盖）+ 轮次失败账本；`CompactionSessionTools` 是工具壳共享的轻量上下文
（状态 + 待压缩历史 + 范围上界），并集中承担引用校验：`[seq=N]` 必须落在
本次压缩范围内且真实存在，`[focus=K]` 必须是本会话 goal 工具声明过的焦点
id——假引用在写入时就失败，模型可重试修。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from g0_core.harness_types.record import Record
from g0_core.harness_types.tool_contract import Result

# 结构化 section 枚举（平铺，对应 opencode SUMMARY_TEMPLATE 的九段）。
SECTIONS = (
    "objective",
    "requirements",
    "decisions",
    "completed",
    "active",
    "blocked",
    "next_move",
    "relevant_files",
    "important_context",
)

# commit 定稿必须有 objective。
REQUIRED_SECTIONS = ("objective",)

# [seq=N] / [focus=K] 引用标记：section 文本里的可查索引。
# 支持合并与区间写法：`[seq=35,36]`、`[seq=10-15]`（数学区间）、`[seq=10..15]`；
# 展开后每个数字都单独校验。seq 就是记录的 id（历史里唯一、稳定的锚点）。
_REF_BODY = r"\d+(?:\s*(?:\.\.|-)\s*\d+)?(?:\s*[,，、]\s*\d+(?:\s*(?:\.\.|-)\s*\d+)?)*"
_SEQ_REF = re.compile(r"\[seq=(" + _REF_BODY + r")\]")
_FOCUS_REF = re.compile(r"\[focus=(" + _REF_BODY + r")\]")
_TOKEN_SPLIT = re.compile(r"\s*[,，、]\s*")
_RANGE_SPLIT = re.compile(r"\s*(?:\.\.|-)\s*")
# 一个区间引用最多展开多少个号（防 [seq=1-999999] 撑爆校验）。
_MAX_RANGE_SPAN = 1000


def expand_ref_numbers(body: str) -> list[int] | None:
    """把引用体 `1,2` / `3-5` / `3..5` 展开成数字列表；非法（倒序/过大）返回 None。"""
    values: list[int] = []
    for token in _TOKEN_SPLIT.split(body):
        bounds = _RANGE_SPLIT.split(token)
        if len(bounds) == 1:
            values.append(int(bounds[0]))
        elif len(bounds) == 2:
            low, high = int(bounds[0]), int(bounds[1])
            if high < low or high - low > _MAX_RANGE_SPAN:
                return None
            values.extend(range(low, high + 1))
        else:
            return None
    return values


@dataclass(slots=True)
class SectionDraft:
    """一个结构化 section 的草稿：markdown bullet 文本与校验通过的引用。"""
    section: str
    text: str
    refs: tuple[tuple[str, int], ...] = ()  # (kind, id)：kind ∈ {"seq", "focus"}


@dataclass(slots=True)
class DeclaredSegment:
    """压缩前已由 plan 声明并落库的段：prompt 里说明，模型可用 [seq]/[focus] 引用。"""
    from_seq: int
    to_seq: int
    note: str
    focus_id: int | None = None  # goal/focus 声明行的焦点 id（goal 行为 None）


class CompactionState:
    """内部会话的累积产物：结构化 section 草稿与轮次失败账本。

    section 可反复写（后写覆盖整段）；`drop` 清空一个 section；`committed`
    后一切再写都失败（整体封存）。
    """

    __slots__ = ("sections", "committed", "round_failures")

    def __init__(self) -> None:
        """初始空草稿：没有 section、未 commit、无本轮失败。"""
        self.sections: dict[str, SectionDraft] = {}
        self.committed: bool = False
        # 本轮（自上次 begin_round 起）的动作失败结果；commit 握手按「最终轮无失败」放行。
        self.round_failures: list[Result] = []

    def begin_round(self) -> None:
        """开启新一轮动作记账：清空上一轮的失败结果（先前轮的失败不毒化）。"""
        self.round_failures.clear()

    @property
    def round_clean(self) -> bool:
        """当前轮是否有失败动作。"""
        return not self.round_failures

    def section_written(self, section: str) -> bool:
        """该 section 是否已有内容。"""
        return section in self.sections


class CompactionSessionTools:
    """context 工具共享的会话上下文；由内部会话编排器构造并传入工具壳。

    `compactable_until` 是本次压缩的范围上界（待压缩区间最后一条记录的 seq）；
    `history` 提供 [seq=N] 锚点存在性校验；`declared` 是 plan 已声明的
    goal/focus 段（prompt 说明里带 focus id）；`valid_focus_ids` 是本会话
    goal 工具已声明的焦点 id 集合，[focus=K] 校验的口径。
    """

    def __init__(
        self,
        state: CompactionState,
        history: list[Record],
        compactable_until: int,
        declared: tuple[DeclaredSegment, ...] = (),
        valid_focus_ids: tuple[int, ...] = (),
    ) -> None:
        """state 是共享草稿；history/compactable_until 用于锚点校验，declared 是声明段。"""
        self.state = state
        self.history = history
        self.compactable_until = compactable_until
        self.declared = declared
        self.valid_focus_ids = frozenset(valid_focus_ids)

    # ---- 引用校验 ----
    def anchor_exists(self, seq: int) -> bool:
        """seq 是否是本次压缩范围内真实存在的记录 id。"""
        return any(record.id == seq for record in self.history)

    def seq_problem(self, seq: int) -> str | None:
        """校验一个 [seq=N] 引用：范围与存在性；合法返回 None。"""
        if seq < 0 or seq > self.compactable_until:
            return f"seq {seq} not in compactable range [0, {self.compactable_until}]"
        if not self.anchor_exists(seq):
            return f"seq {seq} does not exist in history"
        return None

    def focus_problem(self, focus_id: int) -> str | None:
        """校验一个 [focus=K] 引用：必须是 goal 工具声明过的焦点 id。"""
        if focus_id not in self.valid_focus_ids:
            span = f"1..{max(self.valid_focus_ids)}" if self.valid_focus_ids else "none declared"
            return f"focus {focus_id} does not exist in this session (declared: {span})"
        return None

    def validate_refs(self, text: str) -> tuple[tuple[tuple[str, int], ...], str | None]:
        """提取并校验文本里的全部 [seq=N] / [focus=K] 引用。

        返回 (引用列表, 错误说明)；有假引用时错误说明指出具体哪个引用不存在。
        """
        refs: list[tuple[str, int]] = []
        for match in _SEQ_REF.finditer(text):
            numbers = expand_ref_numbers(match.group(1))
            if numbers is None:
                return (), f"invalid seq reference [{match.group(0)}]"
            for seq in numbers:
                problem = self.seq_problem(seq)
                if problem is not None:
                    return (), problem
                refs.append(("seq", seq))
        for match in _FOCUS_REF.finditer(text):
            numbers = expand_ref_numbers(match.group(1))
            if numbers is None:
                return (), f"invalid focus reference [{match.group(0)}]"
            for focus_id in numbers:
                problem = self.focus_problem(focus_id)
                if problem is not None:
                    return (), problem
                refs.append(("focus", focus_id))
        # 去重保序。
        seen: set[tuple[str, int]] = set()
        unique: list[tuple[str, int]] = []
        for ref in refs:
            if ref not in seen:
                seen.add(ref)
                unique.append(ref)
        return tuple(unique), None

