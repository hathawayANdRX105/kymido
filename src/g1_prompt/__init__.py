"""g1_prompt —— 系统提示契约（静态文本或按状态动态渲染）。仅 re-export。"""

from .prompt import (
    Prompt,
    PromptRenderError,
    default_render,
    default_text,
    goal_reminder,
    history_compacted_note,
    render_with_compaction_note,
)
