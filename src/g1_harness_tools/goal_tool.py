"""`goal` 工具：双层任务状态 —— 主线目标（target，同时一个 active）+ 任务焦点（focus）。

模型用它声明「这个会话在做什么」与「当下正在做什么」（9 个 action，命名按层分组）：
- `target(title, brief?)`：设主线目标；已有 active 目标时拒绝（先 target_complete 收尾）；
- `target_edit(title?, brief?)`：改主线目标的标题/简介；
- `target_complete`：终止 turn 并收尾主线目标与 active 焦点（= 原来的 complete_task）；
- `focus_next(title?, brief?, id?, reason?)`：聚焦 —— 给 title 开新焦点（旧 active
  焦点自动 superseded 并写切换记录）；给 id 切回未完成焦点（必须带 reason）；
- `focus_extend(count?)`：给当前 active 焦点一次性延长工具调用预算（每个焦点只能一次）；
- `focus_complete(id?)`：完成一个焦点（status=done）；省略 id = 当前 active 焦点；
- `focus_cancel(id?, reason)`：取消一个开错的焦点（软删：cancelled 行 + cancel 记录）；
- `focus_edit(id?, title?, brief?)`：改一个焦点的标题/简介；省略 id = 当前 active 焦点；
- `list(limit?, offset?)`：列主线目标 + 最近 limit 条焦点（默认 10；offset 从最新往回跳；带总数）。

落库复用 segments 表：goal 行与 focus 行用 item_type 区分（goal 单行、focus
多行；文本前缀 goal 显示为 target），切换记录是 (item_type="switch",
text="switch: <旧> -> <新> because <原因>", until_id=当前 head)。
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
    "main objective) and the focus (the sub-task you are on now). Actions:\n"
    "- target(title, brief?): set the session's target; rejected while one is\n"
    "  active (finish the turn with target_complete first).\n"
    "- target_edit(title?, brief?): rename or re-brief the active target.\n"
    "- target_complete: finish the turn now (same role as complete_task): put\n"
    "  the final report in the same response's text; closes the target and the\n"
    "  active focus.\n"
    "- focus_next(title?, brief?, id?, reason?): make a focus active. With\n"
    "  title: declare a new focus, superseding the current active one (switch\n"
    "  note recorded). With id: resume that unfinished focus; reason is required\n"
    "  and recorded.\n"
    "- focus_extend(count?): extend the budget of the current active focus once\n"
    "  (0..20 more tool calls); a second extend on the same focus is refused.\n"
    "- focus_complete(id?): mark a focus done (omit id = the active focus).\n"
    "- focus_cancel(id?, reason): cancel a mistaken focus (soft delete): the row\n"
    "  is marked focus[cancelled] and a cancel note is recorded; the seq range\n"
    "  still reaches compaction as a closed, cancelled segment.\n"
    "- focus_edit(id?, title?, brief?): rename or re-brief a focus (omit id =\n"
    "  the active focus).\n"
    "- list(limit?, offset?): show the target and the most recent focuses (limit\n"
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
    """双层任务声明工具（9 动作）：target / target_edit / target_complete / focus_next / focus_extend / focus_complete / focus_cancel / focus_edit / list。"""

    name = GOAL_NAME
    description = GOAL_DESCRIPTION
    risk = Risk.WRITE
    parameters = Parameters(
        properties=(
            Property(
                "action",
                Kind.STRING,
                "target | target_edit | target_complete | focus_next | focus_extend | focus_complete | focus_cancel | focus_edit | list",
                enum_values=(
                    "target",
                    "target_edit",
                    "target_complete",
                    "focus_next",
                    "focus_extend",
                    "focus_complete",
                    "focus_cancel",
                    "focus_edit",
                    "list",
                ),
            ),
            Property("title", Kind.STRING, "target or focus title, for actions target / target_edit / focus_next (new) / focus_edit"),
            Property("brief", Kind.STRING, "one-line brief, for actions target / target_edit / focus_next (new) / focus_edit"),
            Property("id", Kind.INTEGER, "focus id (1..) for focus_next (resume) / focus_complete / focus_cancel / focus_edit; omitted = active focus"),
            Property("reason", Kind.STRING, "why the focus is resumed or cancelled, for actions focus_next (with id) / focus_cancel"),
            Property("count", Kind.INTEGER, "extra tool calls to add to the current focus, for action focus_extend (0..extend_max)"),
            Property("limit", Kind.INTEGER, "how many recent focuses to list, for action list (default 10)"),
            Property("offset", Kind.INTEGER, "skip this many of the newest focuses, for action list"),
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

    def _action_target(self, args: dict[str, Any]) -> str:
        """设主线目标（target）：已有 active 目标时拒绝（先 target_complete 收尾）。"""
        if self._active_goal() is not None:
            raise ToolError("a target is already active; finish the turn with target_complete first")
        title = arg_string(args, "title")
        if not title:
            raise ToolError("target requires title")
        row = _render_row(ITEM_GOAL, STATUS_ACTIVE, title, arg_string(args, "brief") or "")
        segment_id = self._append_rows([(ITEM_GOAL, row, None)])
        return f"target set: {title} (segment {segment_id})"

    def _parse_goal_title(self, text: str) -> str:
        """从 target 行文本取标题（`target[status] 标题 | 简介` 的标题段）。"""
        body = text.split("] ", 1)[-1]
        return body.partition(" | ")[0]

    def _supersede_active_focus(self, head: int) -> str | None:
        """把当前 active 焦点封口（status=superseded，to_seq 封到 head）。

        封口 = 追加一行 superseded 文本（segments 是 append-only 的声明日志，
        不改旧行）；返回旧焦点标题。没有 active 焦点返回 None。
        """
        for _id, status, title, _until in reversed(self._focus_rows()):
            if status == STATUS_ACTIVE:
                self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_SUPERSEDED, title, ""), head)])
                return title
        return None

    def _action_target_edit(self, args: dict[str, Any]) -> str:
        """改主线目标的标题/简介：只覆盖给出的字段，其余保留。"""
        title = arg_string(args, "title")
        brief = arg_string(args, "brief")
        if not title and brief is None:
            raise ToolError("target_edit requires title and/or brief")
        active = self._active_goal()
        if active is None:
            raise ToolError("no active target to edit; call target first")
        text, _until = active
        old_title = self._parse_goal_title(text)
        old_brief = text.partition(" | ")[2]
        new_title = title or old_title
        new_brief = brief if brief is not None else old_brief
        head = self._head()
        self._append_rows([(ITEM_GOAL, _render_row(ITEM_GOAL, STATUS_ACTIVE, new_title, new_brief), head)])
        return f"target edited: {new_title}"

    def _action_focus_next(self, args: dict[str, Any]) -> str:
        """聚焦：title 开新焦点；id + reason 切回未完成焦点（都封口当前 active 并写切换记录）。"""
        row_id = arg_integer(args, "id")
        if row_id is not None:
            return self._resume_focus(row_id, arg_string(args, "reason"))
        title = arg_string(args, "title")
        if not title:
            raise ToolError("focus_next requires title (new focus) or id (resume a focus)")
        head = self._head()
        old = self._supersede_active_focus(head)
        row = _render_row(ITEM_FOCUS, STATUS_ACTIVE, title, arg_string(args, "brief") or "")
        batch: list[tuple[str, str, int | None]] = [(ITEM_FOCUS, row, head)]
        if old is not None:
            batch.append((ITEM_SWITCH, f"switch: {old} -> {title} because focus shift", head))
        segment_id = self._append_rows(batch)
        new_id = next(fid for fid, _status, name, _until in reversed(self._focus_rows()) if name == title)
        return f"focus {new_id} set: {title}" + (f" (previous focus {old} superseded)" if old else "") + f" (segment {segment_id})"

    def _resume_focus(self, focus_id: int, reason: str | None) -> str:
        """切回一个未完成焦点：封口当前焦点并写切换记录（必须给原因）。"""
        if not reason:
            raise ToolError("resuming a focus requires reason")
        rows = self._focus_rows()
        target = self._focus_by_id(rows, focus_id)
        if target is None:
            raise ToolError(f"focus {focus_id} does not exist (valid: 1..{len(rows)})")
        _id, status, title, _until = target
        if status == STATUS_DONE:
            raise ToolError(f"focus {focus_id} ({title}) is already done")
        if status == STATUS_CANCELLED:
            raise ToolError(f"focus {focus_id} ({title}) is cancelled")
        head = self._head()
        old = self._supersede_active_focus(head)
        batch: list[tuple[str, str, int | None]] = [
            (ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_ACTIVE, title, ""), None),
        ]
        if old is not None and old != title:
            batch.append((ITEM_SWITCH, f"switch: {old} -> {title} because {reason}", head))
        elif old is None:
            batch.append((ITEM_SWITCH, f"switch: (none) -> {title} because {reason}", head))
        segment_id = self._append_rows(batch)
        return f"switched to focus {focus_id}: {title}" + (f" ({old} superseded)" if old and old != title else "") + f" (segment {segment_id})"

    def _pick_focus(self, args: dict[str, Any]) -> tuple[int, str, str]:
        """要操作的焦点：给 id 用 id；省略 id 用当前 active 焦点。返回 (id, status, title)。"""
        rows = self._focus_rows()
        focus_id = arg_integer(args, "id")
        if focus_id is None:
            active = [(fid, status, title) for fid, status, title, _until in rows if status == STATUS_ACTIVE]
            if not active:
                raise ToolError("no active focus; pass id (see list)")
            return active[-1]
        target = self._focus_by_id(rows, focus_id)
        if target is None:
            raise ToolError(f"focus {focus_id} does not exist (valid: 1..{len(rows)})")
        _id, status, title, _until = target
        return focus_id, status, title

    def _action_focus_complete(self, args: dict[str, Any]) -> str:
        """完成一个焦点（status=done，封到当前 head）；不给 id 用当前 active 焦点。"""
        focus_id, status, title = self._pick_focus(args)
        if status == STATUS_DONE:
            raise ToolError(f"focus {focus_id} ({title}) is already done")
        head = self._head()
        self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_DONE, title, ""), head)])
        return f"focus {focus_id} done: {title}"

    def _action_focus_edit(self, args: dict[str, Any]) -> str:
        """改一个（未完成）焦点的标题/简介：只覆盖给出的字段；不给 id 用当前 active 焦点。"""
        title = arg_string(args, "title")
        brief = arg_string(args, "brief")
        if not title and brief is None:
            raise ToolError("focus_edit requires title and/or brief")
        focus_id, status, old_title = self._pick_focus(args)
        parsed_brief = self._latest_brief(old_title)
        new_title = title or old_title
        new_brief = brief if brief is not None else parsed_brief
        head = self._head()
        self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, status, new_title, new_brief), head)])
        return f"focus {focus_id} edited: {new_title}"

    def _latest_brief(self, title: str) -> str:
        """某标题最新一行的简介（focus_edit 保留未给出的字段用）。"""
        for _segment_id, _ordinal, item_type, text, _until in reversed(self._load_rows()):
            if item_type != ITEM_FOCUS:
                continue
            parsed = self._parse_focus(text)
            if parsed is not None and parsed[2] == title:
                return parsed[3]
        return ""

    def _action_focus_cancel(self, args: dict[str, Any]) -> str:
        """取消一个开错的焦点（软删）：行标记 focus[cancelled]，行不物理删。

        落库是 append-only：取消 = 追加一行 cancelled 文本 + 一条 switch 形式的
        取消记录（'cancel: <标题> because <原因>'，封到当前 head）。done/superseded
        焦点拒绝（保留切换痕迹）。cancelled 行 list 默认不展示，但压缩声明投影
        必须带上（压缩模型要看到这段工作被取消过）。
        """
        reason = arg_string(args, "reason")
        if not reason:
            raise ToolError("focus_cancel requires reason")
        focus_id, status, title = self._pick_focus(args)
        if status == STATUS_DONE:
            raise ToolError(f"focus {focus_id} ({title}) is done; done rows are kept")
        if status == STATUS_SUPERSEDED:
            raise ToolError(f"focus {focus_id} ({title}) is superseded; switch history is kept")
        if status == STATUS_CANCELLED:
            raise ToolError(f"focus {focus_id} ({title}) is already cancelled")
        head = self._head()
        self._append_rows([
            (ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_CANCELLED, title, ""), head),
            (ITEM_SWITCH, f"cancel: {title} because {reason}", head),
        ])
        return f"focus {focus_id} cancelled: {title}"

    def _action_focus_extend(self, args: dict[str, Any]) -> str:
        """给当前 active 焦点一次性延长工具调用预算（每个焦点只能 extend 一次）。"""
        count = arg_integer(args, "count")
        if count is None:
            count = self._extend_max
        if count < 0 or count > self._extend_max:
            raise ToolError(f"focus_extend count must be between 0 and {self._extend_max}")
        active = [row for row in self._focus_rows() if row[1] == STATUS_ACTIVE]
        if not active:
            raise ToolError("no active focus to extend; call focus_next first")
        fid, _status, title, _until = active[-1]
        _start, _total, used = _scan_focus_meta([(item_type, text, until) for _sid, _ord, item_type, text, until in self._load_rows()])
        if used:
            raise ToolError(
                f"focus {fid} ({title}) was already extended once; split the work and call "
                'goal(action="focus_next", title=...) for the next sub-task'
            )
        head = self._head()
        self._append_rows([(ITEM_EXTEND, f"extend: {title} +{count}", head)])
        return f"focus {fid} ({title}) extended by {count} tool calls (one-time use)"

    def _action_target_complete(self) -> str:
        """终止 turn（与 complete_task 同语义）+ 收尾主线目标与 active 焦点。"""
        parts: list[str] = []
        head = self._head()
        active_goal = self._active_goal()
        if active_goal is not None:
            text, _until = active_goal
            done_row = text.replace(f"[{STATUS_ACTIVE}]", f"[{STATUS_DONE}]", 1)
            self._append_rows([(ITEM_GOAL, done_row, head)])
            parts.append(f"target done: {self._parse_goal_title(text)}")
        for fid, status, title, _until in self._focus_rows():
            if status == STATUS_ACTIVE:
                self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_DONE, title, ""), head)])
                parts.append(f"focus {fid} done: {title}")
                break
        if not parts:
            return "target_complete: no active target or focus; turn complete"
        return "target_complete: " + "; ".join(parts)

    def _visible_focus_rows(self) -> list[tuple[int, str, str]]:
        """可展示的焦点（id 升序）：cancelled 默认不展示（噪音），区间仍进压缩投影。"""
        return [(fid, status, title) for fid, status, title, _until in self._focus_rows() if status != STATUS_CANCELLED]

    def recent_focus_lines(self, limit: int = 10) -> list[str]:
        """最近 limit 个焦点（id 升序尾部）的一行式文本：`focus <id>: [status] title`。"""
        visible = self._visible_focus_rows()
        if limit <= 0:
            return []
        return [f"focus {fid}: [{status}] {title}" for fid, status, title in visible[-limit:]]

    def _action_list(self, args: dict[str, Any]) -> str:
        """list：主线目标 + 最近 limit 条焦点（默认 10）；offset 从最新一条往回跳。"""
        limit = arg_integer(args, "limit")
        offset = arg_integer(args, "offset") or 0
        if limit is not None and limit < 0:
            raise ToolError("list limit must be >= 0")
        if offset < 0:
            raise ToolError("list offset must be >= 0")
        return self.list_text(limit=10 if limit is None else limit, offset=offset)

    def list_text(self, limit: int | None = 10, offset: int = 0) -> str:
        """主线目标 + 最近 focus 窗口（id 升序展示；limit=None 全量；带总数）。

        `offset` 从最新一条往回跳：offset=0 是最近 limit 条；offset=10 是再往前
        limit 条。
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
        for fid, status, title in window:
            marker = "*" if status == STATUS_ACTIVE else " "
            lines.append(f"{marker} focus {fid}: [{status}] {title}")
        return "\n".join(lines)

    # ---- Tool 契约 ----
    def invoke(self, call: Call, env: Env) -> Result:
        """按 action 分发；未知 action 与非法参数都返回失败结果。"""
        del env  # 无 cwd 依赖
        try:
            args = parse_args(call)
            action = arg_string(args, "action")
            match action:
                case "target":
                    return make_result(call, self._action_target(args))
                case "target_edit":
                    return make_result(call, self._action_target_edit(args))
                case "target_complete":
                    return make_result(call, self._action_target_complete())
                case "focus_next":
                    return make_result(call, self._action_focus_next(args))
                case "focus_extend":
                    return make_result(call, self._action_focus_extend(args))
                case "focus_complete":
                    return make_result(call, self._action_focus_complete(args))
                case "focus_cancel":
                    return make_result(call, self._action_focus_cancel(args))
                case "focus_edit":
                    return make_result(call, self._action_focus_edit(args))
                case "list":
                    return make_result(call, self._action_list(args))
                case _:
                    raise ToolError(
                        "action must be target | target_edit | target_complete | focus_next | focus_extend | "
                        "focus_complete | focus_cancel | focus_edit | list"
                    )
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
        f"focus budget exhausted: focus {fid} ({title}) has used {used} tool calls "
        f"(budget {total}). Split the work and move on: call goal(action=\"focus_next\", title=...) for the next "
        "sub-task (call goal(action=\"focus_complete\", id=...) first if this focus is done)."
    )
    if extended:
        warn += " The one-time extend was already used: you MUST split the work into the next focus now."
    else:
        warn += f" Or call goal(action=\"focus_extend\", count=...) ONCE for up to {extend_max} more tool calls."
    return warn

