"""`goal` 工具：双层任务声明 —— 主线目标（goal，同时一个 active）+ 任务焦点（focus）。

模型用它声明「这个会话在做什么」与「当下正在做什么」：
- `set(title, brief?)`：设主线目标；已有 active 主线时拒绝（先 done 收尾）；
- `done()`：收尾主线目标（status=done）；
- `focus(title, brief?)`：声明新焦点：旧 active 焦点自动封口
  （status=superseded，to_seq 封到当前 head），并写一条切换记录；
- `switch(focus_id, reason)`：切回某个未完成焦点：同样封口当前焦点并写
  切换记录（从什么切到什么、为什么）；
- `finish(id)`：完成一个焦点（status=done）；
- `extend(count?)`：给当前 active 焦点一次性延长工具调用预算（每个焦点只能一次，
  count 0..extend_max，落一条 item_type="extend" 的语言行）；
- `complete`：终止 turn 并收尾主线目标（= 原来的 complete_task：最终报告放在
  同一响应正文；没有 active 目标时也允许，只表示 turn 完成）；
- `list`：列主线目标与焦点栈。

落库复用 segments 表：goal 行与 focus 行用 item_type 区分（goal 单行、focus
多行），切换记录是 (item_type="switch", text="switch: <旧> -> <新> because
<原因>", until_id=当前 head)。切换记录落库后成为压缩时段边界的锚点。
压缩衔接保持「声明优先」：goal/focus 行的 seq 区间直接成为 segments（见
agent_loop._load_declared_segments），内部会话只覆盖无声明区间。

命名定稿：主线 goal（同时一个 active）+ 焦点 focus；工具名 goal，焦点层
action 保持 focus。后续改名只动常量与 `__init__` re-export。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk, ToolError
from g1_harness_tools.common.args import ArgsError, arg_integer, arg_string, parse_args
from g1_harness_tools.common.results import make_result

GOAL_NAME = "goal"

GOAL_DESCRIPTION = (
    "Declare the two-layer task state of this conversation: the main goal and\n"
    "the current focus. Actions:\n"
    "- set(title, brief?): set the session's main goal; rejected when one is\n"
    "  already active (call done first).\n"
    "- done: close the main goal as done.\n"
    "- focus(title, brief?): declare a new focus; the previous active focus is\n"
    "  automatically superseded (pinned to the current head) with a switch note.\n"
    "- switch(focus_id, reason): resume an unfinished focus; the current focus\n"
    "  is superseded the same way, and a switch note is recorded.\n"
    "- finish(id): mark one focus done.\n"
    "- extend(count?): extend the budget of the current active focus once (0..20\n"
    "  more tool calls); a second extend on the same focus is refused.\n"
    "- complete: finish the turn now (same role as complete_task): put the final\n"
    "  report in the same response's text; closes the active goal and focus.\n"
    "- edit(id, title?, brief?): rename or re-brief the main goal (id 0) or one\n"
    "  focus; only the given fields change, the rest is kept.\n"
    "- cancel(id, reason): cancel a mistaken focus (soft delete): the row is\n"
    "  marked focus[cancelled] and a cancel note (switch form) is recorded; the\n"
    "  seq range still reaches compaction as a closed, cancelled segment so the\n"
    "  handoff sees the work was tried and dropped. The main goal cannot be\n"
    "  cancelled (close it with done); done or superseded focuses are refused.\n"
    "- delete(id): alias of cancel without a reason.\n"
    "- list(limit?, offset?): show the main goal and the focus stack, paginated\n"
    "  (limit/offset over focuses, id ascending); the output states the total\n"
    "  count.\n"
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
    """一行 segments 文本：`focus[active] 标题 | 简介`（简介可空）。"""
    body = f"{title} | {brief}".strip(" |")
    return f"{item_type}[{status}] {body}"


class GoalTool:
    """双层任务声明工具：set / done / focus / switch / finish / list。"""

    name = GOAL_NAME
    description = GOAL_DESCRIPTION
    risk = Risk.WRITE
    parameters = Parameters(
        properties=(
            Property("action", Kind.STRING, "set | done | focus | switch | finish | extend | complete | edit | cancel | delete | list", enum_values=("set", "done", "focus", "switch", "finish", "extend", "complete", "edit", "cancel", "delete", "list")),
            Property("title", Kind.STRING, "goal or focus title, for actions set / focus / edit"),
            Property("brief", Kind.STRING, "one-line brief, for actions set / focus / edit"),
            Property("focus_id", Kind.INTEGER, "1-based id of an unfinished focus, for actions switch / finish"),
            Property("id", Kind.INTEGER, "0 = main goal, 1.. = focus id, for actions edit / cancel / delete"),
            Property("reason", Kind.STRING, "why the switch or the cancel happens, for actions switch / cancel"),
            Property("count", Kind.INTEGER, "extra tool calls to add to the current focus, for action extend (0..extend_max)"),
            Property("limit", Kind.INTEGER, "how many focuses to list, for action list (omit = all)"),
            Property("offset", Kind.INTEGER, "first focus index to list, 0-based, for action list"),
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

    def _action_set(self, args: dict[str, Any]) -> str:
        """设主线目标：已有 active 主线时拒绝（先 done 收尾）。"""
        if self._active_goal() is not None:
            raise ToolError("a main goal is already active; call done first")
        title = arg_string(args, "title")
        if not title:
            raise ToolError("set requires title")
        row = _render_row(ITEM_GOAL, STATUS_ACTIVE, title, arg_string(args, "brief") or "")
        segment_id = self._append_rows([(ITEM_GOAL, row, None)])
        return f"goal set: {title} (segment {segment_id})"

    def _action_done(self) -> str:
        """收尾主目标：active goal 行的 text 标记为 done（重写一行）。"""
        active = self._active_goal()
        if active is None:
            raise ToolError("no active main goal; call set first")
        text, _until = active
        done_row = text.replace(f"[{STATUS_ACTIVE}]", f"[{STATUS_DONE}]", 1)
        self._append_rows([(ITEM_GOAL, done_row, self._head())])
        title = self._parse_goal_title(text)
        return f"goal done: {title}"

    def _parse_goal_title(self, text: str) -> str:
        """从 goal 行文本取标题（`goal[status] 标题 | 简介` 的标题段）。"""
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

    def _action_focus(self, args: dict[str, Any]) -> str:
        """声明新焦点：旧 active 焦点自动封口并写切换记录。"""
        title = arg_string(args, "title")
        if not title:
            raise ToolError("focus requires title")
        head = self._head()
        old = self._supersede_active_focus(head)
        row = _render_row(ITEM_FOCUS, STATUS_ACTIVE, title, arg_string(args, "brief") or "")
        batch: list[tuple[str, str, int | None]] = [(ITEM_FOCUS, row, head)]
        if old is not None:
            batch.append((ITEM_SWITCH, f"switch: {old} -> {title} because focus shift", head))
        segment_id = self._append_rows(batch)
        return f"focus set: {title}" + (f" (previous focus {old} superseded)" if old else "") + f" (segment {segment_id})"

    def _action_switch(self, args: dict[str, Any]) -> str:
        """切回一个未完成焦点：封口当前焦点并写切换记录（含原因）。"""
        focus_id = arg_integer(args, "focus_id")
        reason = arg_string(args, "reason")
        if focus_id is None:
            raise ToolError("switch requires integer focus_id")
        if not reason:
            raise ToolError("switch requires reason")
        rows = self._focus_rows()
        target = self._focus_by_id(rows, focus_id)
        if target is None:
            raise ToolError(f"focus {focus_id} does not exist (valid: 1..{len(rows)})")
        _id, status, title, _until = target
        if status == STATUS_DONE:
            raise ToolError(f"focus {focus_id} ({title}) is already done")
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

    def _action_finish(self, args: dict[str, Any]) -> str:
        """完成一个焦点（status=done，封到当前 head）。"""
        focus_id = arg_integer(args, "focus_id")
        if focus_id is None:
            raise ToolError("finish requires integer focus_id")
        rows = self._focus_rows()
        target = self._focus_by_id(rows, focus_id)
        if target is None:
            raise ToolError(f"focus {focus_id} does not exist (valid: 1..{len(rows)})")
        _id, status, title, _until = target
        if status == STATUS_DONE:
            raise ToolError(f"focus {focus_id} ({title}) is already done")
        head = self._head()
        self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_DONE, title, ""), head)])
        return f"focus done: {title}"

    def _action_edit(self, args: dict[str, Any]) -> str:
        """改主线（id=0）或焦点行的标题/简介：只覆盖给出的字段，其余保留。"""
        row_id = arg_integer(args, "id")
        title = arg_string(args, "title")
        brief = arg_string(args, "brief")
        if row_id is None:
            raise ToolError("edit requires integer id (0 = main goal, 1.. = focus)")
        if not title and brief is None:
            raise ToolError("edit requires title and/or brief")
        if row_id == 0:
            active = self._active_goal()
            if active is None:
                raise ToolError("no main goal to edit; call set first")
            text, _until = active
            old_title = self._parse_goal_title(text)
            old_brief = text.partition(" | ")[2]
            new_title = title or old_title
            new_brief = brief if brief is not None else old_brief
            head = self._head()
            self._append_rows([(ITEM_GOAL, _render_row(ITEM_GOAL, STATUS_ACTIVE, new_title, new_brief), head)])
            return f"goal edited: {new_title}"
        rows = self._focus_rows()
        target = self._focus_by_id(rows, row_id)
        if target is None:
            raise ToolError(f"focus {row_id} does not exist (valid: 1..{len(rows)})")
        _id, status, old_title, _until = target
        parsed_brief = self._latest_brief(old_title)
        new_title = title or old_title
        new_brief = brief if brief is not None else parsed_brief
        head = self._head()
        self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, status, new_title, new_brief), head)])
        return f"focus {row_id} edited: {new_title}"

    def _latest_brief(self, title: str) -> str:
        """某标题最新一行的简介（edit 保留未给出的字段用）。"""
        for _segment_id, _ordinal, item_type, text, _until in reversed(self._load_rows()):
            if item_type != ITEM_FOCUS:
                continue
            parsed = self._parse_focus(text)
            if parsed is not None and parsed[2] == title:
                return parsed[3]
        return ""

    def _action_cancel(self, args: dict[str, Any], require_reason: bool) -> str:
        """取消一个开错的焦点（软删）：行标记 focus[cancelled]，行不物理删。

        落库是 append-only：取消 = 追加一行 cancelled 文本 + 一条 switch 形式的
        取消记录（'cancel: <标题> because <原因>'，封到当前 head）。主线不许
        取消（用 done 收尾）；done/superseded 焦点拒绝（保留切换痕迹）。cancelled
        行 list 默认不展示，但压缩声明投影必须带上（压缩模型要看到这段工作被取消过）。
        """
        row_id = arg_integer(args, "id")
        reason = arg_string(args, "reason")
        if row_id is None:
            raise ToolError("cancel requires integer id (1.. = focus)")
        if row_id == 0:
            raise ToolError("the main goal cannot be cancelled; close it with done")
        if require_reason and not reason:
            raise ToolError("cancel requires reason")
        rows = self._focus_rows()
        target = self._focus_by_id(rows, row_id)
        if target is None:
            raise ToolError(f"focus {row_id} does not exist (valid: 1..{len(rows)})")
        _id, status, title, _until = target
        if status == STATUS_DONE:
            raise ToolError(f"focus {row_id} ({title}) is done; done rows are kept")
        if status == STATUS_SUPERSEDED:
            raise ToolError(f"focus {row_id} ({title}) is superseded; switch history is kept")
        if status == STATUS_CANCELLED:
            raise ToolError(f"focus {row_id} ({title}) is already cancelled")
        head = self._head()
        why = reason or "(no reason given)"
        self._append_rows([
            (ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_CANCELLED, title, ""), head),
            (ITEM_SWITCH, f"cancel: {title} because {why}", head),
        ])
        return f"focus {row_id} cancelled: {title}"

    def _action_extend(self, args: dict[str, Any]) -> str:
        """给当前 active 焦点一次性延长工具调用预算（每个焦点只能 extend 一次）。"""
        count = arg_integer(args, "count")
        if count is None:
            count = self._extend_max
        if count < 0 or count > self._extend_max:
            raise ToolError(f"extend count must be between 0 and {self._extend_max}")
        active = [row for row in self._focus_rows() if row[1] == STATUS_ACTIVE]
        if not active:
            raise ToolError("no active focus to extend; call focus first")
        fid, _status, title, _until = active[-1]
        _start, _total, used = _scan_focus_meta([(item_type, text, until) for _sid, _ord, item_type, text, until in self._load_rows()])
        if used:
            raise ToolError(
                f"focus {fid} ({title}) was already extended once; split the work and call "
                'goal(action="focus", title=...) for the next sub-task'
            )
        head = self._head()
        self._append_rows([(ITEM_EXTEND, f"extend: {title} +{count}", head)])
        return f"focus {fid} ({title}) extended by {count} tool calls (one-time use)"

    def _action_complete(self) -> str:
        """终止 turn（与 complete_task 同语义）+ 收尾主线目标与 active 焦点。"""
        parts: list[str] = []
        head = self._head()
        active_goal = self._active_goal()
        if active_goal is not None:
            text, _until = active_goal
            done_row = text.replace(f"[{STATUS_ACTIVE}]", f"[{STATUS_DONE}]", 1)
            self._append_rows([(ITEM_GOAL, done_row, head)])
            parts.append(f"goal done: {self._parse_goal_title(text)}")
        for fid, status, title, _until in self._focus_rows():
            if status == STATUS_ACTIVE:
                self._append_rows([(ITEM_FOCUS, _render_row(ITEM_FOCUS, STATUS_DONE, title, ""), head)])
                parts.append(f"focus {fid} done: {title}")
                break
        if not parts:
            return "complete: no active goal or focus; turn complete"
        return "complete: " + "; ".join(parts)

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
        """list：主目标 + 焦点栈，limit/offset 分页（输出带总数）。"""
        limit = arg_integer(args, "limit")
        offset = arg_integer(args, "offset") or 0
        if limit is not None and limit < 0:
            raise ToolError("list limit must be >= 0")
        if offset < 0:
            raise ToolError("list offset must be >= 0")
        return self.list_text(limit=limit, offset=offset)

    def list_text(self, limit: int | None = None, offset: int = 0) -> str:
        """主目标 + 焦点栈概览文本（list 动作与压缩状态块共用）。

        focus 行按 id 升序；limit/offset 分页（limit=None 全量），输出带总数量。
        """
        lines: list[str] = []
        goal_line: str | None = None
        for _segment_id, _ordinal, item_type, text, _until in self._load_rows():
            if item_type == ITEM_GOAL:
                goal_line = text
        lines.append("goal: (none)" if goal_line is None else f"goal: {goal_line}")
        visible = self._visible_focus_rows()
        if not visible:
            lines.append("focus: (none)")
            return "\n".join(lines)
        total = len(visible)
        start = max(0, offset)
        window = visible[start:] if limit is None else visible[start : start + max(0, limit)]
        if limit is None:
            head = f"focus: {total} total"
        elif window:
            head = f"focus: {total} total (offset {start}, limit {limit}; showing {start + 1}-{start + len(window)})"
        else:
            head = f"focus: {total} total (offset {start}, limit {limit}; empty page)"
        lines.append(head)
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
                case "set":
                    return make_result(call, self._action_set(args))
                case "done":
                    return make_result(call, self._action_done())
                case "focus":
                    return make_result(call, self._action_focus(args))
                case "switch":
                    return make_result(call, self._action_switch(args))
                case "finish":
                    return make_result(call, self._action_finish(args))
                case "edit":
                    return make_result(call, self._action_edit(args))
                case "cancel":
                    return make_result(call, self._action_cancel(args, require_reason=True))
                case "delete":
                    return make_result(call, self._action_cancel(args, require_reason=False))
                case "extend":
                    return make_result(call, self._action_extend(args))
                case "complete":
                    return make_result(call, self._action_complete())
                case "list":
                    return make_result(call, self._action_list(args))
                case _:
                    raise ToolError("action must be set | done | focus | switch | finish | extend | complete | edit | cancel | delete | list")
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
        f"(budget {total}). Split the work and move on: call goal(action=\"focus\", title=...) for the next "
        "sub-task (call goal(action=\"finish\", focus_id=...) first if this focus is done)."
    )
    if extended:
        warn += " The one-time extend was already used: you MUST split the work into the next focus now."
    else:
        warn += f" Or call goal(action=\"extend\", count=...) ONCE for up to {extend_max} more tool calls."
    return warn

