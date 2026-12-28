"""协议纠正提醒的文本取用：触发条件在 agent_loop（何时发），文本在 prompts/reminders/。

这里只是注册表的薄封装：常量名保留（调用方 `from .reminders import ...`），
但取值走函数，prompt 文本 reload 后新文本对下一次纠正生效。
"""

from __future__ import annotations

from g1_prompt import registry as prompt_registry


def reminder_final_missing() -> str:
    """报告缺失：要把报告和完成调用放在同一个响应里。"""
    return prompt_registry.text("reminders/final_missing")


def reminder_batch_rejected() -> str:
    """完成调用混批被拒。"""
    return prompt_registry.text("reminders/batch_rejected")


def reminder_empty_arguments() -> str:
    """完成调用参数不合规。"""
    return prompt_registry.text("reminders/empty_arguments")


def reminder_tool_failures() -> str:
    """连续工具调用失败。"""
    return prompt_registry.text("reminders/tool_failures")


def complete_accepted() -> str:
    """完成调用被接受的回执。"""
    return prompt_registry.text("reminders/complete_accepted")
