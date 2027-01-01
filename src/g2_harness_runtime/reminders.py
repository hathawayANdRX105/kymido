"""回复协议提醒的文本取用：触发条件在 agent_loop，文本在 prompts/reminders/。

取值走函数，prompt 文本 reload 后下一次提醒生效。
"""

from __future__ import annotations

from g1_prompt import registry as prompt_registry


def reminder_goal_open() -> str:
    """stop + 有正文，但目标还开着：先收尾目标，再重新回复。"""
    return prompt_registry.text("reminders/goal_open")


def reminder_goal_open_hard() -> str:
    """目标开着且多次提前 stop：升级话术，仍不终止。"""
    return prompt_registry.text("reminders/goal_open_hard")


def reminder_empty_reply() -> str:
    """stop + 空正文：模型停了却没给用户任何回复。"""
    return prompt_registry.text("reminders/empty_reply")


def reminder_tool_failures() -> str:
    """连续工具调用失败。"""
    return prompt_registry.text("reminders/tool_failures")
