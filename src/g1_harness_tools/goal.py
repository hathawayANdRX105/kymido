"""`goal` 工具：任务状态 —— 主线目标（target，同时一个 active）+ 当前焦点（focus，不断切换）。

设计意图：用「声明出来的状态」模拟节点工作流（LangGraph 的节点/边），但不在运行时
引入图引擎——target 是整条工作流的目标，focus 是一个节点，focus 切换就是边；
switch 记录落库后成为压缩时段的边界锚点。focus 与 record 挂钩：每次 goal 调用在
entries 里是一条 tool_call/tool_result，focus 行的 until_id 是 record seq，所以
「某段工作对应哪些记录」能靠 seq 区间查出来（压缩与查询都吃这份数据）。

命令按层分组，避免「名词当动作」的伪命令（target 层 5 个、focus 层 2 个）：
- `set(title, brief?)`：设主线目标（已有 active 拒绝）；
- `update(title?, brief?)`：改标题/简介；
- `cancel`：放弃主线目标（写一行 target[cancelled]，之后可 set 新目标；不结束 turn）；
- `done`：完成协议——结束 turn 并收尾目标与 active 焦点。它是唯一的完成调用：
  `complete_task` 已并入 goal、不再是独立工具；
- `show(limit?, offset?)`：列 target + 最近 limit 条焦点（默认 20，offset 从最新
  往回跳，带总数）；
- `focus_next(title, brief?)`：切到下一个焦点（旧 active 自动 superseded，写 switch 记录）；
- `focus_extend(count?)`：一次性延长当前焦点预算（每焦点一次，count 0..extend_max）。

focus 的切换是线性的（同时只有一个 active focus）——但**focus 本身有持久 id**：
分配后写进 segments 行文本（`focus#3[active] 标题 | 简介`），active / superseded /
done / cancelled 各行同 id、终生不变，已用过的 id 不重用。压缩投影与 `[focus=K]`
引用都读这个 id；`show` / reminder 也带 `focus#N` 前缀。旧数据里没有 `#N` 的行按
「标题首现序」补派生 id，保证历史会话可读。命令面只管切，没有删除/修改/完成命令
（要改就切走）。早期做过 focus 栈 + id + switch/edit/cancel，命令数翻倍且互相
重叠，删掉了。预算由 FocusGuard 管（超预算拒绝非 goal 调用并提醒 focus_next 或
focus_extend；底层只是计数，不改变执行语义）。

落库复用 segments 表：goal 行与 focus 行用 item_type 区分（goal 单行、focus
多行；文本前缀 goal 显示为 target，表里仍存 goal 兼容旧数据）；switch 记录是压缩
段边界锚点。压缩衔接保持「声明优先」：goal/focus 行的 seq 区间直接成为 segments
（见 agent_loop._load_declared_segments），内部会话只覆盖无声明区间。
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, ToolError
from g1_harness_tools.common.args import ArgsError, arg_integer, arg_string, parse_args
from g1_harness_tools.common.results import make_result

GOAL_NAME = "goal"

GOAL_DESCRIPTION = (
    "Track what this session is working on: one long-term target and the current sub-task focus. The target "
    "is the whole job, and each focus is one part of it. "
    "Begin with `action=set` and a `title`, plus an optional `brief`. Setting is refused while a target is "
    "still open: close it first with `action=done`, or give it up with `action=cancel`. "
    "`action=update` rewrites the target's title and brief. "
    "`action=show` lists the target and the most recent focuses. `limit` defaults to 20, `offset` counts back "
    "from the newest, and the output states the total. "
    "`action=focus_next` and `action=focus_extend` both move the work along. `focus_next` closes the current "
    "focus and opens the next one, taking a `title` and an optional `brief`. `focus_extend` keeps the same "
    "focus and adds `count` extra tool calls, up to __EXTEND_MAX__, and each focus may extend only once. "
    "A focus starts with a budget of __BUDGET__ tool calls, counted from when it opens: every tool call other "
    "than `goal` counts toward it. When the budget runs out, tool calls are refused until you move on with "
    "`focus_next`, or extend the current focus once with `focus_extend`. "
    "`action=done` is the only completion call. Write the final report in the text of the same response that "
    "makes the call, and call no other tool there. It closes the target and the focus. "
    "Example, one call per line:\n```json\n"
    "{\"action\":\"set\",\"title\":\"fix the login timeout\"}\n"
    "{\"action\":\"focus_next\",\"title\":\"read the auth client\"}\n"
    "{\"action\":\"done\"}\n"
    "```\n"
    "The `done` call and the final report go in the same response."
)

ITEM_GOAL = "goal"
ITEM_FOCUS = "focus"
ITEM_SWITCH = "switch"
ITEM_EXTEND = "extend"

# 焦点状态的文本前缀（落在 text 头部，segments 表没有独立 status 列）。
STATUS_ACTIVE = "active"
STATUS_DONE = "done"
STATUS_SUPERSEDED = "superseded"
STATUS_CANCELLED = "cancelled"


# focus 行的持久 id 写在文本里：`focus#3[active] 标题 | 简介`。id 一旦分配终生
# 不变（active / superseded / done / cancelled 各行同 id），压缩投影与 [focus=K]
# 引用都读它。target 行没有 id。行格式的解析统一走下面的 parse_segment_line。

def _render_row(item_type: str, status: str, title: str, brief: str, focus_id: int | None = None) -> str:
    """一行 segments 文本：`focus#3[active] 标题 | 简介` / `target[active] 标题 | 简介`。

    focus 行带持久 id（focus_id）；target 行不带。item_type 是存储用的类型
    （goal / focus），文本前缀把 goal 显示成 target。
    """
    body = f"{title} | {brief}".strip(" |")
    if item_type == ITEM_GOAL:
        return f"target[{status}] {body}"
    if focus_id is None:
        return f"focus[{status}] {body}"
    return f"focus#{focus_id}[{status}] {body}"


# ---- segments 行文本的唯一解析口径 ----
# 行格式：`target[status] 标题 | 简介` / `focus#N[status] 标题 | 简介`。
# goal 工具（写方）与 g2 的声明投影（读方）都从这里解析，避免两处正则漂移。
_TARGET_ROW = re.compile(r"^target\[([a-z]+)\] ?(.*)$")
_FOCUS_ROW = re.compile(r"^focus#(\d+)\[([a-z]+)\] ?(.*)$")
_FOCUS_ROW_LEGACY = re.compile(r"^focus\[([a-z]+)\] ?(.*)$")


@dataclass(frozen=True, slots=True)
class SegmentLine:
    """一条 segments 行解析后的内容：类型、状态、标题、简介、focus id。"""
    item_type: str          # "target" | "focus"
    status: str
    title: str
    brief: str
    focus_id: int | None = None


def parse_segment_line(item_type: str, text: str) -> SegmentLine | None:
    """解析一条 goal/focus 行文本；不是这两类行返回 None。

    这是行格式的唯一入口：写方（GoalTool）与读方（g2 声明投影）都调它，
    格式变化只改这里一次。旧行没有 `#N` 时 focus_id 为 None。
    """
    if item_type == ITEM_GOAL:
        match = _TARGET_ROW.match(text)
        if match is None:
            return None
        body = match.group(2)
        title, _, brief = body.partition(" | ")
        return SegmentLine("target", match.group(1), title, brief)
    if item_type == ITEM_FOCUS:
        match = _FOCUS_ROW.match(text)
        if match is not None:
            body = match.group(3)
            title, _, brief = body.partition(" | ")
            return SegmentLine("focus", match.group(2), title, brief, int(match.group(1)))
        legacy = _FOCUS_ROW_LEGACY.match(text)
        if legacy is None:
            return None
        body = legacy.group(2)
        title, _, brief = body.partition(" | ")
        return SegmentLine("focus", legacy.group(1), title, brief)
    return None


class GoalTool:
    """任务状态工具：target 的 set/update/cancel/done/show + focus 的 focus_next / focus_extend。"""

    name = GOAL_NAME
    description = GOAL_DESCRIPTION
    risk = Risk.WRITE
    parameters = Parameters(
        properties=(
            Property(
                "action",
                Kind.STRING,
                "set | update | cancel | done | show | focus_next | focus_extend",
                enum_values=("set", "update", "cancel", "done", "show", "focus_next", "focus_extend"),
            ),
            Property("title", Kind.STRING, "target title for set and update, next focus title for focus_next"),
            Property("brief", Kind.STRING, "one-line brief for set, update and focus_next"),
            Property("count", Kind.INTEGER, "extra tool calls added to the current focus, for action focus_extend, 0..__EXTEND_MAX__, one per focus"),
            Property("limit", Kind.INTEGER, "how many recent focuses to show, for action show, default 20"),
            Property("offset", Kind.INTEGER, "how many of the NEWEST focuses to skip, counting back from the newest, for action show"),
        ),
        required=("action",),
    )

    def __init__(self, storage: Any, agent_id: int, extend_max: int = 20, head: Any = None, budget_tools: int = 30) -> None:
        """storage 提供焦点编号分配、切换记录与焦点行落库（segments 表）。

        extend_max 是一次 extend 可加的次数上限（0..extend_max），与
        Options.focus_extend_tools 同值；budget_tools 是一个 focus 的工具调用预算，与
        Options.focus_budget_tools 同值，只用于描述里的数值。
        `head` 是活 head 的回调（返回当前会话最后一条记录的 seq）：运行中 turn 的记录还没落盘，
        storage 的 head 是上一个 turn 的；给了回调就用它（scheduler 传 agent.records 的活 head）。
        """
        self._storage = storage
        self._agent_id = agent_id
        self._extend_max = extend_max
        self._head_fn = head
        # 描述与参数说明里的预算/extend 上限跟着配置走：
        # 文本里有 JSON 花括号，不能用 str.format，用占位替换。
        self.description = GOAL_DESCRIPTION.replace("__EXTEND_MAX__", str(extend_max)).replace("__BUDGET__", str(budget_tools))
        self.parameters = Parameters(
            properties=tuple(
                Property(prop.name, prop.kind, prop.description.replace("__EXTEND_MAX__", str(extend_max)), prop.items, prop.enum_values)
                for prop in self.parameters.properties
            ),
            required=self.parameters.required,
        )

    # ---- 落库辅助 ----
    def _head(self) -> int:
        """当前会话 head（最后一条记录的 seq；空会话为 0）。

        有活 head 回调时用它（turn 进行中记录还在内存里，storage 的 head 落后）；
        否则退回 storage 的 next_ids - 1（离线/测试场景）。
        """
        if self._head_fn is not None:
            return int(self._head_fn())
        return self._storage.next_ids(self._agent_id).seq - 1

    def _append_rows(self, rows: list[tuple[str, str, int | None]]) -> int:
        """把一批行落为新 segment 批，返回批号。"""
        segment_id = self._storage.next_segment_id(self._agent_id)
        self._storage.append_segment(self._agent_id, segment_id, rows)
        return segment_id

    def _load_rows(self) -> list[tuple[int, int, str, str, int | None]]:
        """全部 segments 行：(segment_id, ordinal, item_type, text, until_id)，按序。"""
        return [
            (row.segment_id, row.ordinal, row.item_type, row.text, row.until_id)
            for row in self._storage.load_segments(self._agent_id)
        ]

    def _parse_focus(self, text: str) -> tuple[int | None, str, str, str] | None:
        """解析 focus 行文本 → (focus_id, status, title, brief)；非 focus 行返回 None。"""
        parsed = parse_segment_line(ITEM_FOCUS, text)
        if parsed is None:
            return None
        return (parsed.focus_id, parsed.status, parsed.title, parsed.brief)

    def _focus_rows(self) -> list[tuple[int, str, str, int | None]]:
        """全部焦点：(focus_id, status, title, until_id)，按 focus_id 升序。

        一个焦点终生一个 id（active → superseded / done / cancelled 各行的 id 相同），
        状态取该 id 的最后一行。旧数据里没有 `#N` 的行按「标题首现序」补派生 id，
        保证历史会话仍可读。
        """
        latest: dict[int, tuple[str, str, int | None]] = {}
        derived: dict[str, int] = {}
        next_derived = 1
        for _segment_id, _ordinal, item_type, text, until_id in self._load_rows():
            parsed = self._parse_focus(text)
            if parsed is None:
                continue
            parsed_id, status, title, _brief = parsed
            if parsed_id is None:
                if title not in derived:
                    derived[title] = next_derived
                    next_derived += 1
                parsed_id = derived[title]
            latest[parsed_id] = (status, title, until_id)
        return [(fid, latest[fid][0], latest[fid][1], latest[fid][2]) for fid in sorted(latest)]

    def _next_focus_id(self) -> int:
        """下一个焦点 id：现有最大 id + 1（从 1 起；已用过的 id 不重用）。"""
        rows = self._focus_rows()
        return (max(fid for fid, _s, _t, _u in rows) + 1) if rows else 1

    # ---- 动作 ----
    def _active_goal(self) -> tuple[str, int | None] | None:
        """最后一条 goal 行的状态：active 时返回 (文本, until)，否则 None。

        segments 是 append-only 的声明日志：主目标状态只看最后一行。
        """
        last: tuple[str, int | None] | None = None
        for _segment_id, _ordinal, item_type, text, until in self._load_rows():
            if item_type == ITEM_GOAL:
                last = (text, until)
        if last is not None and f"[{STATUS_ACTIVE}]" in last[0]:
            return last
        return None

    def _active_focus(self) -> tuple[int, str, str, int | None] | None:
        """当前 active 焦点（同时只有一个）：(id, status, title, until)；没有返回 None。"""
        for fid, status, title, until in self._focus_rows():
            if status == STATUS_ACTIVE:
                return fid, status, title, until
        return None

    def _parse_goal_title(self, text: str) -> str:
        """从 target 行文本取标题（走 parse_segment_line，与读方同口径）。"""
        parsed = parse_segment_line(ITEM_GOAL, text)
        return parsed.title if parsed is not None else ""

    def target_line(self) -> str:
        """主线目标一行：`target: active, 标题 | 简介` 或 `target: none`。

        存储行是 `target[active] …`，展示时拆开写（提醒/压缩 prompt 都用它）。
        """
        goal_line: str | None = None
        for _segment_id, _ordinal, item_type, text, _until in self._load_rows():
            if item_type == ITEM_GOAL:
                goal_line = text
        if goal_line is None:
            return "target: none"
        parsed = parse_segment_line(ITEM_GOAL, goal_line)
        if parsed is None:
            return f"target: {goal_line}"
        brief = f" | {parsed.brief}" if parsed.brief else ""
        return f"target: {parsed.status}, {parsed.title}{brief}"

    def _supersede_active_focus(self, head: int) -> str | None:
        """把当前 active 焦点封口（superseded，封到 head），返回旧标题；没有返回 None。

        写的新行沿用该焦点的持久 id。
        """
        active = self._active_focus()
        if active is None:
            return None
        fid, _status, title, _until = active
        self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_SUPERSEDED, title, "", fid), head)])
        return title

    # ---- 动作：target 的 set / update / cancel / done / show；focus 只有 focus_next ----
    def _action_set(self, args: dict[str, Any]) -> str:
        """set：设主线目标；已有 active 目标时拒绝（先 done 或 cancel）。"""
        if self._active_goal() is not None:
            raise ToolError("a target is already active. Close it with done, or cancel it first")
        title = arg_string(args, "title")
        if not title:
            raise ToolError("set requires title")
        row = _render_row(ITEM_GOAL, STATUS_ACTIVE, title, arg_string(args, "brief") or "")
        segment_id = self._append_rows([(ITEM_GOAL, row, None)])
        return f"target set: {title}, segment {segment_id}"

    def _action_update(self, args: dict[str, Any]) -> str:
        """update：改主线目标的标题/简介，只覆盖给出的字段。"""
        title = arg_string(args, "title")
        brief = arg_string(args, "brief")
        if not title and brief is None:
            raise ToolError("update requires title and/or brief")
        active = self._active_goal()
        if active is None:
            raise ToolError("no active target to update. Call set first")
        text, _until = active
        old_title = self._parse_goal_title(text)
        old_brief = text.partition(" | ")[2]
        new_title = title or old_title
        new_brief = brief if brief is not None else old_brief
        head = self._head()
        self._append_rows([(ITEM_GOAL, _render_row(ITEM_GOAL, STATUS_ACTIVE, new_title, new_brief), head)])
        return f"target updated: {new_title}"

    def _action_cancel(self, args: dict[str, Any]) -> str:
        """cancel：放弃主线目标，并一并取消当前 active 焦点（focus 不能挂在已取消的目标下）。"""
        del args  # 无参数
        active = self._active_goal()
        if active is None:
            raise ToolError("no active target to cancel")
        text, _until = active
        title = self._parse_goal_title(text)
        brief = text.partition(" | ")[2]
        head = self._head()
        batch: list[tuple[str, str, int | None]] = [
            (ITEM_GOAL, _render_row(ITEM_GOAL, STATUS_CANCELLED, title, brief), head)
        ]
        parts = [f"target cancelled: {title}"]
        active_focus = self._active_focus()
        if active_focus is not None:
            fid, _status, focus_title, _until = active_focus
            batch.append((ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_CANCELLED, focus_title, "", fid), head))
            batch.append((ITEM_SWITCH, f"cancel: {focus_title} because target cancelled", head))
            parts.append(f"focus cancelled: {focus_title}")
        self._append_rows(batch)
        return " and ".join(parts)

    def _action_done(self) -> str:
        """done：完成协议——结束 turn 并收尾主线目标与当前 active 焦点（唯一完成调用）。"""
        parts: list[str] = []
        head = self._head()
        active_goal = self._active_goal()
        if active_goal is not None:
            text, _until = active_goal
            done_row = text.replace(f"[{STATUS_ACTIVE}]", f"[{STATUS_DONE}]", 1)
            self._append_rows([(ITEM_GOAL, done_row, head)])
            parts.append(f"target done: {self._parse_goal_title(text)}")
        active_focus = self._active_focus()
        if active_focus is not None:
            fid, _status, focus_title, _until = active_focus
            self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_DONE, focus_title, "", fid), head)])
            parts.append(f"focus done: {focus_title}")
        if not parts:
            return "done: no active target or focus, nothing to close"
        return "done: " + " and ".join(parts)

    def _action_focus_next(self, args: dict[str, Any]) -> str:
        """focus_next：切到下一个焦点（旧 active 自动 superseded，写 switch 记录）。

        新焦点分配一个持久 id（现有最大 id + 1），写进行文本；之后它的
        superseded / done / cancelled 行都用同一个 id，压缩投影按 id 引用。
        """
        title = arg_string(args, "title")
        if not title:
            raise ToolError("focus_next requires title")
        head = self._head()
        old = self._supersede_active_focus(head)
        focus_id = self._next_focus_id()
        row = _render_row(ITEM_FOCUS, STATUS_ACTIVE, title, arg_string(args, "brief") or "", focus_id)
        batch: list[tuple[str, str, int | None]] = [(ITEM_FOCUS, row, head)]
        if old is not None:
            batch.append((ITEM_SWITCH, f"switch: {old} -> {title} because focus next", head))
        segment_id = self._append_rows(batch)
        return f"focus set: {title}" + (f", previous focus {old} superseded" if old else "") + f", segment {segment_id}"

    def _action_focus_extend(self, args: dict[str, Any]) -> str:
        """focus_extend：一次性延长当前 active 焦点预算（每焦点仅一次，count 0..extend_max）。"""
        count = arg_integer(args, "count")
        if count is None:
            count = self._extend_max
        if count < 0 or count > self._extend_max:
            raise ToolError(f"focus_extend count must be between 0 and {self._extend_max}")
        active = self._active_focus()
        if active is None:
            raise ToolError("no active focus to extend")
        _fid, _status, title, _until = active
        # 「同一焦点只能 extend 一次」按 extend 行判断（append-only 日志里最近一次换焦点之后
        # 是否已有 extend）；预算计数在 focus_progress 里按 goal 调用 seq 算。
        _start, _total, used = self._extend_used()
        if used:
            raise ToolError(f"focus {title} was already extended once. Call focus_next for the next focus")
        head = self._head()
        self._append_rows([(ITEM_EXTEND, f"extend: {title} +{count}", head)])
        return f"focus extended: {title} +{count} tool calls, once per focus"

    def _extend_used(self) -> tuple[int, int, bool]:
        """当前焦点是否已 extend：(起点 head, 已加额度, 是否用过)。

        看 segments 行：最近一次 focus/switch 行之后是否有 extend 行。只要本焦点内
        出现过 extend 就算用过（focus_extend 每焦点仅一次）。
        """
        total = 0
        used = False
        start: int | None = None
        for _segment_id, _ordinal, item_type, text, until in self._load_rows():
            if item_type in (ITEM_FOCUS, ITEM_SWITCH) and until is not None:
                start = until
                total = 0
                used = False
            elif item_type == ITEM_EXTEND and start is not None:
                total += _extend_amount(text)
                used = True
        return (start or 0), total, used

    def _visible_focus_rows(self) -> list[tuple[int, str, str]]:
        """可展示的焦点（id 升序）：cancelled 默认不展示（噪音），区间仍进压缩投影。"""
        return [(fid, status, title) for fid, status, title, _until in self._focus_rows() if status != STATUS_CANCELLED]

    def recent_focus_lines(self, limit: int = 10) -> list[str]:
        """最近 limit 个焦点（id 升序尾部）的一行式文本：`focus#3 active: 标题`。"""
        visible = self._visible_focus_rows()
        if limit <= 0:
            return []
        return [f"focus#{fid} {status}: {title}" for fid, status, title in visible[-limit:]]

    def _action_show(self, args: dict[str, Any]) -> str:
        """show：主线目标 + 最近 limit 条焦点（默认 20）；offset 从最新一条往回跳。"""
        limit = arg_integer(args, "limit")
        offset = arg_integer(args, "offset") or 0
        if limit is not None and limit < 0:
            raise ToolError("show limit must be >= 0")
        if offset < 0:
            raise ToolError("show offset must be >= 0")
        return self.list_text(limit=20 if limit is None else limit, offset=offset)

    def list_text(self, limit: int | None = 20, offset: int = 0) -> str:
        """主线目标 + 最近 focus 窗口（id 升序展示；limit=None 全量；带总数）。

        `offset` 从最新一条往回跳：offset=0 是最近 limit 条；offset=10 是再往前 limit 条。
        """
        lines: list[str] = [self.target_line()]
        visible = self._visible_focus_rows()
        if not visible:
            lines.append("focus: none")
            return "\n".join(lines)
        total = len(visible)
        offset = max(0, offset)
        end = total - offset
        if limit is None:
            window = visible[:end] if end > 0 else []
            lines.append(f"focus: {total} total")
        else:
            start = max(0, end - limit) if end > 0 else 0
            window = visible[start:end] if end > 0 else []
            if window:
                lines.append(
                    f"focus: {total} total, showing {start + 1}-{end} of {total}, limit {limit}, offset {offset}"
                )
            else:
                lines.append(f"focus: {total} total, empty page, limit {limit}, offset {offset}")
        for fid, status, title in window:
            marker = "*" if status == STATUS_ACTIVE else " "
            lines.append(f"{marker} focus#{fid} {status}: {title}")
        return "\n".join(lines)

    # ---- Tool 契约 ----
    def invoke(self, call: Call, env: Env) -> Result:
        """按 action 分发；未知 action 与非法参数都返回失败结果。"""
        del env  # 无 cwd 依赖
        try:
            args = parse_args(call)
            action = arg_string(args, "action")
            match action:
                case "set":
                    return make_result(call, self._action_set(args))
                case "update":
                    return make_result(call, self._action_update(args))
                case "cancel":
                    return make_result(call, self._action_cancel(args))
                case "done":
                    return make_result(call, self._action_done())
                case "show":
                    return make_result(call, self._action_show(args))
                case "focus_next":
                    return make_result(call, self._action_focus_next(args))
                case "focus_extend":
                    return make_result(call, self._action_focus_extend(args))
                case _:
                    raise ToolError("action must be set | update | cancel | done | show | focus_next | focus_extend")
        except (ToolError, ArgsError) as exc:
            return make_result(call, f"goal failed: {exc}", failed=True)


def _extend_amount(text: str) -> int:
    """从 extend 行文本（`extend: <标题> +N`）取 N；解析不出返回 0。"""
    _head, sep, tail = text.rpartition("+")
    if not sep:
        return 0
    try:
        return int(tail.split()[0])
    except (ValueError, IndexError):
        return 0


# 会重置预算计数的 goal 动作：换目标 / 换焦点 / 放弃 / 收尾。
_BUDGET_RESET_ACTIONS = ("set", "focus_next", "cancel", "done")
# 会追加预算的 goal 动作（一次性延长）。
_BUDGET_EXTEND_ACTION = "focus_extend"


def _goal_call_action(record: Any) -> str | None:
    """记录若是一次 goal 工具调用，返回它的 action；否则 None。"""
    from g0_core.harness_types.record import ToolCallPart

    part = record.part
    if not isinstance(part, ToolCallPart) or part.call.name != GOAL_NAME:
        return None
    try:
        parsed = json.loads(part.call.arguments or "{}")
    except ValueError:
        return None
    action = parsed.get("action") if isinstance(parsed, dict) else None
    return action if isinstance(action, str) else None


def focus_progress(
    records: Sequence[Any],
    extend_max: int,
) -> tuple[int, int, bool]:
    """当前焦点的预算进度：(已用工具调用数, 已 extend 的额度, 是否 extend 过)。

    起点用**最近一次换焦点的 goal 调用自己的 record seq**，不用 focus 行的 until_id
    （until 是声明时的会话 head；turn 进行中 head 不变，同一 turn 内切多个焦点时
    计数不会重置，新焦点会立刻被判超预算）。

    口径：起点之后、非 goal 的工具调用计入；`focus_extend` 把额度加上去并标记 used。
    没有换焦点的 goal 调用时起点为 0（本会话尚未声明焦点，计数从会话开头算）。
    """
    from g0_core.harness_types.record import ToolCallPart

    start = 0
    extend_total = 0
    extended = False
    for record in records:
        action = _goal_call_action(record)
        if action is not None:
            if action in _BUDGET_RESET_ACTIONS:
                start = record.id
                extend_total = 0
                extended = False
            elif action == _BUDGET_EXTEND_ACTION:
                parsed = _goal_extend_amount(record)
                extend_total += min(parsed, extend_max)
                extended = True
            continue
        if record.id <= start:
            continue
    used = sum(
        1
        for record in records
        if record.id > start and isinstance(record.part, ToolCallPart) and record.part.call.name != GOAL_NAME
    )
    return used, extend_total, extended


def _goal_extend_amount(record: Any) -> int:
    """一次 focus_extend 调用要加的额度（缺省 = extend_max）。"""
    from g0_core.harness_types.record import ToolCallPart

    part = record.part
    if not isinstance(part, ToolCallPart):
        return 0
    try:
        parsed = json.loads(part.call.arguments or "{}")
    except ValueError:
        return 0
    count = parsed.get("count") if isinstance(parsed, dict) else None
    return count if isinstance(count, int) and not isinstance(count, bool) else 0


def focus_budget_reason(
    storage: Any,
    agent_id: int,
    records: Sequence[Any],
    budget: int,
    extend_max: int,
) -> str | None:
    """active focus 的工具调用预算检查：超预算返回拒绝文本，否则 None。

    计数用 `focus_progress`（起点是最近一次换焦点的 goal 调用，turn 内切换也会重置）；
    `focus_extend` 把额度加上去并只能一次。没有 active focus 时不限（由提醒引导）。
    """
    tool = GoalTool(storage, agent_id)
    active = [(fid, title) for fid, status, title, _until in tool._focus_rows() if status == STATUS_ACTIVE]
    if not active:
        return None
    _fid, title = active[-1]
    used, extend_total, extended = focus_progress(records, extend_max)
    total = budget + extend_total
    if used <= total:
        return None
    warn = (
        f"focus budget exhausted: focus {title} has used {used} tool calls against a budget of {total}. "
        "Split the work and move on: call `goal(action=\"focus_next\", title=...)` for the next focus."
    )
    if extended:
        warn += " The one-time `focus_extend` was already used, so you must move to the next focus now."
    else:
        warn += f" Or call `goal(action=\"focus_extend\", count=...)` once for up to {extend_max} more tool calls."
    return warn
