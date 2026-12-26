"""`goal` 工具：双层任务状态 —— 主线目标（target，同时一个 active）+ 任务焦点（focus，同时一个 active）。

一个 type 枚举（target | focus）+ 四个动词 action：
- `create(type, title, brief?)`：type=target 设主线目标（已有 active 拒绝）；
  type=focus 开下一个焦点（当前已有 active 焦点时拒绝——先 finish 它）；
- `update(type, title?, brief?, count?)`：type=target 改标题/简介；type=focus
  一次性延长当前焦点预算（count 0..extend_max；focus 不可改名，要改就 finish 再 create）；
- `finish(type, status?, reason?)`：type=target 结束 turn 并收尾目标/焦点（= 原来的
  complete_task）；type=focus 关闭当前焦点：status=done（默认）或 cancelled（必填 reason）；
- `query(limit?, offset?)`：列 target + 最近 limit 条焦点（默认 10；offset 从最新往回跳；带总数）。

焦点是线性的：create → finish，一次一个 active；没有 id、没有回切、没有 superseded。
落库复用 segments 表：goal 行与 focus 行用 item_type 区分（goal 单行、focus 多行；
文本前缀 goal 显示为 target）；取消写一条 switch 形式的取消记录（压缩段边界锚点）。
压缩衔接保持「声明优先」：goal/focus 行的 seq 区间直接成为 segments（见
agent_loop._load_declared_segments），内部会话只覆盖无声明区间。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, ToolError
from g1_harness_tools.common.args import ArgsError, arg_integer, arg_string, parse_args
from g1_harness_tools.common.results import make_result

GOAL_NAME = "goal"

GOAL_DESCRIPTION = (
    "Declare the two-layer task state of this conversation: the target (the one\n"
    "long-term objective) and the focus (the single current sub-task). One type\n"
    "enum (target | focus) and four actions:\n"
    "- create(type, title, brief?): type=target sets the session's target\n"
    "  (rejected while one is active); type=focus starts the next focus (rejected\n"
    "  while a focus is active — finish it first).\n"
    "- update(type, title?, brief?, count?): type=target renames or re-briefs the\n"
    "  target; type=focus extends the current focus's tool-call budget once\n"
    "  (count 0..20, omit = max).\n"
    "- finish(type, status?, reason?): type=target finishes the turn now (same\n"
    "  role as complete_task: put the final report in the same response's text);\n"
    "  type=focus closes the current focus: status=done (default) or cancelled\n"
    "  (reason required).\n"
    "- query(limit?, offset?): show the target and the most recent focuses (limit\n"
    "  defaults to 10, offset counts back from the newest); the output states\n"
    "  the total count.\n"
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


def _render_row(item_type: str, status: str, title: str, brief: str) -> str:
    """一行 segments 文本：`focus[active] 标题 | 简介`（简介可空）。

    item_type 是存储用的类型（goal / focus）；文本前缀把 goal 显示成 target。
    """
    label = "target" if item_type == ITEM_GOAL else item_type
    body = f"{title} | {brief}".strip(" |")
    return f"{label}[{status}] {body}"


class GoalTool:
    """双层任务状态工具：type=target|focus × action=create|update|finish|query。"""

    name = GOAL_NAME
    description = GOAL_DESCRIPTION
    risk = Risk.WRITE
    parameters = Parameters(
        properties=(
            Property("action", Kind.STRING, "create | update | finish | query", enum_values=("create", "update", "finish", "query")),
            Property("type", Kind.STRING, "target | focus, for actions create / update / finish", enum_values=("target", "focus")),
            Property("title", Kind.STRING, "target or focus title, for actions create / update (target)"),
            Property("brief", Kind.STRING, "one-line brief, for actions create / update (target)"),
            Property("count", Kind.INTEGER, "extra tool calls to add to the current focus, for action update (type=focus, 0..extend_max)"),
            Property("status", Kind.STRING, "done | cancelled, for action finish (type=focus; default done)", enum_values=("done", "cancelled")),
            Property("reason", Kind.STRING, "why the focus is cancelled, for action finish (type=focus, status=cancelled)"),
            Property("limit", Kind.INTEGER, "how many recent focuses to show, for action query (default 10)"),
            Property("offset", Kind.INTEGER, "skip this many of the newest focuses, for action query"),
        ),
        required=("action",),
    )

    def __init__(self, storage: Any, agent_id: int, extend_max: int = 20, head: Any = None) -> None:
        """storage 提供焦点编号分配、切换记录与焦点行落库（segments 表）。

        extend_max 是一次 extend 可加的次数上限（0..extend_max），与
        Options.focus_extend_tools 同值。`head` 是活 head 的回调（返回当前会话
        最后一条记录的 seq）：运行中 turn 的记录还没落盘，storage 的 head 是上
        一个 turn 的；给了回调就用它（scheduler 传 agent.records 的活 head）。
        """
        self._storage = storage
        self._agent_id = agent_id
        self._extend_max = extend_max
        self._head_fn = head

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

    def _parse_focus(self, text: str) -> tuple[int, str, str, str] | None:
        """解析 focus 行文本 → (id, status, title, brief)；非 focus 行返回 None。

        id 是该批内 focus 行的 1 起序号（同一批内唯一，跨批递增由出现顺序保证：
        切回时模型用 list 里看到的 id）。
        """
        if not text.startswith(f"{ITEM_FOCUS}["):
            return None
        head, _, tail = text.partition("] ")
        status = head[len(f"{ITEM_FOCUS}["):]
        body = tail
        title, _, brief = body.partition(" | ")
        return (0, status, title, brief)

    def _focus_rows(self) -> list[tuple[int, str, str, int | None]]:
        """全部焦点：(id, status, title, until_id)，每个标题一个 id，状态取该标题最新一行。

        被取消的标题（status=cancelled）仍占 id，list 默认不展示，声明投影仍带区间。
        """
        latest: dict[str, tuple[str, int | None]] = {}
        order: list[str] = []
        for _segment_id, _ordinal, item_type, text, until_id in self._load_rows():
            parsed = self._parse_focus(text)
            if parsed is None:
                continue
            _id, status, title, _brief = parsed
            if title not in order:
                order.append(title)
            latest[title] = (status, until_id)
        return [(index + 1, latest[title][0], title, latest[title][1]) for index, title in enumerate(order)]

    def _next_focus_id(self, rows: list[tuple[int, str, str, int | None]]) -> int:
        """下一个焦点 id：现有不同标题数 + 1（1 起，跨批递增）。"""
        return len(rows) + 1

    def _focus_by_id(self, rows: list[tuple[int, str, str, int | None]], focus_id: int) -> tuple[int, str, str, int | None] | None:
        """按 1 起 id 取 focus 行。"""
        if focus_id < 1 or focus_id > len(rows):
            return None
        return rows[focus_id - 1]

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

    def _type_of(self, args: dict[str, Any]) -> str:
        """取并校验 type 参数：target | focus。"""
        kind = arg_string(args, "type")
        if kind not in ("target", "focus"):
            raise ToolError("type must be target or focus")
        return kind

    def _active_focus(self) -> tuple[int, str, str, int | None] | None:
        """当前 active 焦点（同时只有一个）：(id, status, title, until)；没有返回 None。"""
        for fid, status, title, until in self._focus_rows():
            if status == STATUS_ACTIVE:
                return fid, status, title, until
        return None

    def _parse_goal_title(self, text: str) -> str:
        """从 target 行文本取标题（`target[status] 标题 | 简介` 的标题段）。"""
        body = text.split("] ", 1)[-1]
        return body.partition(" | ")[0]

    # ---- 动作（4 个动词：create / update / finish / query） ----
    def _action_create(self, args: dict[str, Any]) -> str:
        """create：type=target 设主线目标；type=focus 开下一个焦点（当前没有 active 焦点时）。"""
        kind = self._type_of(args)
        title = arg_string(args, "title")
        if kind == "target":
            if self._active_goal() is not None:
                raise ToolError("a target is already active; finish the turn with goal(action=finish, type=target) first")
            if not title:
                raise ToolError("create target requires title")
            row = _render_row(ITEM_GOAL, STATUS_ACTIVE, title, arg_string(args, "brief") or "")
            segment_id = self._append_rows([(ITEM_GOAL, row, None)])
            return f"target created: {title} (segment {segment_id})"
        if not title:
            raise ToolError("create focus requires title")
        if self._active_focus() is not None:
            raise ToolError("a focus is already active; finish it first: goal(action=finish, type=focus)")
        head = self._head()
        row = _render_row(ITEM_FOCUS, STATUS_ACTIVE, title, arg_string(args, "brief") or "")
        segment_id = self._append_rows([(ITEM_FOCUS, row, head)])
        return f"focus created: {title} (segment {segment_id})"

    def _action_update(self, args: dict[str, Any]) -> str:
        """update：type=target 改标题/简介；type=focus 一次性延长当前焦点预算（不可改标题）。"""
        kind = self._type_of(args)
        title = arg_string(args, "title")
        brief = arg_string(args, "brief")
        if kind == "target":
            if not title and brief is None:
                raise ToolError("update target requires title and/or brief")
            active = self._active_goal()
            if active is None:
                raise ToolError("no active target to update; create one first")
            text, _until = active
            old_title = self._parse_goal_title(text)
            old_brief = text.partition(" | ")[2]
            new_title = title or old_title
            new_brief = brief if brief is not None else old_brief
            head = self._head()
            self._append_rows([(ITEM_GOAL, _render_row(ITEM_GOAL, STATUS_ACTIVE, new_title, new_brief), head)])
            return f"target updated: {new_title}"
        if title is not None or brief is not None:
            raise ToolError(
                "a focus cannot be edited; finish it (goal action=finish type=focus) and create the next one"
            )
        count = arg_integer(args, "count")
        if count is None:
            count = self._extend_max
        if count < 0 or count > self._extend_max:
            raise ToolError(f"update focus count must be between 0 and {self._extend_max}")
        active_focus = self._active_focus()
        if active_focus is None:
            raise ToolError("no active focus to extend; create one first")
        _fid, _status, focus_title, _until = active_focus
        _start, _total, used = _scan_focus_meta(
            [(item_type, text, until) for _sid, _ord, item_type, text, until in self._load_rows()]
        )
        if used:
            raise ToolError(
                f"focus {focus_title} was already extended once; finish it and create the next one "
                "(goal action=create type=focus)"
            )
        head = self._head()
        self._append_rows([(ITEM_EXTEND, f"extend: {focus_title} +{count}", head)])
        return f"focus extended: {focus_title} +{count} tool calls (one-time use)"

    def _action_finish(self, args: dict[str, Any]) -> str:
        """finish：type=target 结束 turn 并收尾目标；type=focus 关闭当前焦点（status=done|cancelled）。"""
        kind = self._type_of(args)
        if kind == "target":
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
                _fid, _status, focus_title, _until = active_focus
                self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_DONE, focus_title, ""), head)])
                parts.append(f"focus done: {focus_title}")
            if not parts:
                return "target finish: no active target or focus; turn complete"
            return "target finish: " + "; ".join(parts)
        status = (arg_string(args, "status") or "done").lower()
        if status not in ("done", "cancelled"):
            raise ToolError("finish focus status must be done or cancelled")
        active_focus = self._active_focus()
        if active_focus is None:
            raise ToolError("no active focus to finish")
        _fid, _status, focus_title, _until = active_focus
        head = self._head()
        if status == "done":
            self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_DONE, focus_title, ""), head)])
            return f"focus finished: {focus_title}"
        reason = arg_string(args, "reason")
        if not reason:
            raise ToolError("finish focus with status=cancelled requires reason")
        self._append_rows([
            (ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_CANCELLED, focus_title, ""), head),
            (ITEM_SWITCH, f"cancel: {focus_title} because {reason}", head),
        ])
        return f"focus cancelled: {focus_title}"

    def _visible_focus_rows(self) -> list[tuple[int, str, str]]:
        """可展示的焦点（id 升序）：cancelled 默认不展示（噪音），区间仍进压缩投影。"""
        return [(fid, status, title) for fid, status, title, _until in self._focus_rows() if status != STATUS_CANCELLED]

    def recent_focus_lines(self, limit: int = 10) -> list[str]:
        """最近 limit 个焦点（id 升序尾部）的一行式文本：`[status] title`。"""
        visible = self._visible_focus_rows()
        if limit <= 0:
            return []
        return [f"[{status}] {title}" for _fid, status, title in visible[-limit:]]

    def _action_query(self, args: dict[str, Any]) -> str:
        """query：主线目标 + 最近 limit 条焦点（默认 10）；offset 从最新一条往回跳。"""
        limit = arg_integer(args, "limit")
        offset = arg_integer(args, "offset") or 0
        if limit is not None and limit < 0:
            raise ToolError("query limit must be >= 0")
        if offset < 0:
            raise ToolError("query offset must be >= 0")
        return self.list_text(limit=10 if limit is None else limit, offset=offset)

    def list_text(self, limit: int | None = 10, offset: int = 0) -> str:
        """主线目标 + 最近 focus 窗口（id 升序展示；limit=None 全量；带总数）。

        `offset` 从最新一条往回跳：offset=0 是最近 limit 条；offset=10 是再往前 limit 条。
        """
        lines: list[str] = []
        goal_line: str | None = None
        for _segment_id, _ordinal, item_type, text, _until in self._load_rows():
            if item_type == ITEM_GOAL:
                goal_line = text
        lines.append("target: (none)" if goal_line is None else f"target: {goal_line}")
        visible = self._visible_focus_rows()
        if not visible:
            lines.append("focus: (none)")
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
                    f"focus: {total} total (showing {start + 1}-{end} of {total}; limit {limit}, offset {offset})"
                )
            else:
                lines.append(f"focus: {total} total (limit {limit}, offset {offset}; empty)")
        for _fid, status, title in window:
            marker = "*" if status == STATUS_ACTIVE else " "
            lines.append(f"{marker} [{status}] {title}")
        return "\n".join(lines)

    # ---- Tool 契约 ----
    def invoke(self, call: Call, env: Env) -> Result:
        """按 action 分发；未知 action 与非法参数都返回失败结果。"""
        del env  # 无 cwd 依赖
        try:
            args = parse_args(call)
            action = arg_string(args, "action")
            match action:
                case "create":
                    return make_result(call, self._action_create(args))
                case "update":
                    return make_result(call, self._action_update(args))
                case "finish":
                    return make_result(call, self._action_finish(args))
                case "query":
                    return make_result(call, self._action_query(args))
                case _:
                    raise ToolError("action must be create | update | finish | query (with type=target|focus)")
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


def _scan_focus_meta(rows: list[tuple[str, str, int | None]]) -> tuple[int | None, int, bool]:
    """扫描 (item_type, text, until_id) 行：返回 (当前 focus 声明 head, 已 extend 总量, 是否 extend 过)。

    focus / switch 行（until 非空）是一次焦点声明的开始（until = 声明时的 head seq），
    extend 行是同一焦点内的一次性延长（until >= start 才算）。
    """
    start: int | None = None
    total = 0
    used = False
    for item_type, text, until in rows:
        if item_type in (ITEM_FOCUS, ITEM_SWITCH) and until is not None:
            start = until
            total = 0
            used = False
        elif item_type == ITEM_EXTEND and until is not None and start is not None and until >= start:
            total += _extend_amount(text)
            used = True
    return start, total, used


def focus_budget_reason(
    storage: Any,
    agent_id: int,
    records: Sequence[Any],
    budget: int,
    extend_max: int,
) -> str | None:
    """active focus 的工具调用预算检查：超预算返回拒绝文本，否则 None。

    计数口径：当前 active focus 声明（focus / switch 行的 until = 声明时 head）之后的
    工作型工具调用（`goal` 自己不算）。一次 extend 把预算加上去（count 由模型给）。
    没有 active focus 时不限（模型还没声明焦点，由提醒引导）。
    """
    from g0_core.harness_types.record import ToolCallPart

    rows = [(row.item_type, row.text, row.until_id) for row in storage.load_segments(agent_id)]
    start, extend_total, extended = _scan_focus_meta(rows)
    if start is None:
        return None
    tool = GoalTool(storage, agent_id)
    active = [(fid, title) for fid, status, title, _until in tool._focus_rows() if status == STATUS_ACTIVE]
    if not active:
        return None
    fid, title = active[-1]
    used = sum(
        1
        for record in records
        if record.id > start
        and isinstance(record.part, ToolCallPart)
        and record.part.call.name != GOAL_NAME
    )
    total = budget + extend_total
    if used <= total:
        return None
    warn = (
        f"focus budget exhausted: focus ({title}) has used {used} tool calls "
        f"(budget {total}). Split the work and move on: call goal(action=\"finish\", type=\"focus\") and "
        "goal(action=\"create\", type=\"focus\", title=...) for the next sub-task."
    )
    if extended:
        warn += " The one-time extend was already used: you MUST split the work into the next focus now."
    else:
        warn += f" Or call goal(action=\"update\", type=\"focus\", count=...) ONCE for up to {extend_max} more tool calls."
    return warn

