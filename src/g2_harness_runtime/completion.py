"""回复完成协议：这条回复什么时候算完成，什么时候继续请求。纯规则函数，不碰存储。

判定依据是协议层的事实（g0 的 `Response.finish_reason`，上游直接给的），不是模型
自己声明的——旧协议靠「模型必须调 done 工具」间接声明，现在改为：

- `finish_reason == "stop"` 且正文可见：模型自己认为这轮回复说完了。没有目标
  （active goal）打开时它就是最终回复，直接定稿。这对应实测规律：tool_calls 轮
  的正文基本为空，stop 一定附带正文（见 scripts/finish_probe.py）。
- `finish_reason == "tool_calls"`：工具轮，回复还没结束，执行工具。
- stop 但正文不可见：模型停了却什么都没说——不是回复，要求它重说。
- length / 断联在解析层就抛 ModelCallError（Truncated / IncompleteStream /
  ReadFailed），走重试，到不了这里。

任务优先：目标打开时 stop 一律不算完成——扣住正文、继续请求，提醒先把目标收尾
（`goal(action="done")` 完成 / `goal(action="cancel")` 放弃），然后重新回复。
目标开着就一直请求，这同时挡住了上游提前返回 stop 200 的情况。

提醒文本在 prompts/reminders/（goal_open.md 软 / goal_open_hard.md 第三次起）。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from enum import Enum

from g0_core.harness_types.tool_contract import (
    Call,
    Tool,
)

# 空回复连续多少次就放弃（不再请求）：模型反复 stop 却不说话，不是笔误。
MAX_EMPTY_REPLY_RETRY = 2
# stop+有正文但目标还开着：连续这么多次后提醒升级成硬话术（仍不终止——目标开着
# 就一直请求，收尾出口是 goal(done)/cancel）。
GOAL_OPEN_HARD_AFTER = 2
MAX_TRANSIENT_RETRIES = 3

# 协议纠正提醒的文本不在这里：见 reminders.py（取用 prompts/reminders/*.md）。


class ReplyVerdict(Enum):
    """一次模型响应在回复协议下的归类。"""

    TOOL_CALLS = "tool_calls"   # 有工具调用：执行工具，回复未结束
    FINAL = "final"             # 定稿：stop + 可见正文 + 无目标
    GOAL_OPEN = "goal_open"     # stop + 可见正文 + 目标打开：扣住正文，继续请求
    EMPTY = "empty"             # stop + 不可见正文：不是回复，要求重说


def has_visible_text(text: str) -> bool:
    """回复至少要有可读字符；只有标点或空白（例如占位符 "..."）不算回复。"""
    for ch in text:
        if ch.isalnum() or ord(ch) >= 0x80:
            return True
    return False


def classify_reply(has_tool_calls: bool, finish_reason: str | None, text: str, goal_open: bool) -> ReplyVerdict:
    """按协议事实分类。`finish_reason` 缺失（上游没给）按 stop 处理——与实测一致。"""
    if has_tool_calls:
        return ReplyVerdict.TOOL_CALLS
    if not has_visible_text(text):
        return ReplyVerdict.EMPTY
    if goal_open:
        return ReplyVerdict.GOAL_OPEN
    return ReplyVerdict.FINAL


def prepare_tools(tools: Sequence[Tool]) -> tuple[Tool, ...]:
    """本 turn 的工具表：原样保留（直接下发，注入类工具在装配期已就位）。

    保留这个入口是为了让 agent loop 与内部压缩会话共用同一个「组工具表」步骤，
    以后要注入控制工具时只有一个地方改。
    """
    return tuple(tools)


def is_goal_close(call: Call) -> bool:
    """一次调用是否是目标收尾（`goal(action="done")`）：收目标、随后重发回复。"""
    if call.name != "goal":
        return False
    try:
        parsed = json.loads(call.arguments or "{}")
    except (ValueError, TypeError):
        return False
    return isinstance(parsed, dict) and parsed.get("action") == "done"
