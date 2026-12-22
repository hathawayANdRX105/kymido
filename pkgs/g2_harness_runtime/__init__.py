"""g2_harness_runtime —— 嵌入式 Harness 运行时：Agent loop、完成协议、工具调度、Scheduler、Runtime 与工作区浏览。"""

from . import agent_loop, completion, runtime, scheduler, tool_dispatch, workspace
from .agent_loop import Agent, AgentError, Turn
from .completion import (
    COMPLETE_TASK_NAME,
    MAX_PROTOCOL_CORRECTIONS,
    MAX_TRANSIENT_RETRIES,
    REMINDER_BATCH_REJECTED,
    REMINDER_FINAL_MISSING,
    SYSTEM_PROMPT,
    ResponseVerdict,
    first_completion_call,
    has_visible_text,
    is_complete_arguments,
    prepare_tools,
)
from .runtime import (
    DEFAULT_CONTEXT_WINDOW,
    PreparedTurn,
    Runtime,
    RuntimeConfig,
    Status,
    TurnSlot,
)
from .scheduler import Scheduler, SchedulerError
from .tool_dispatch import dispatch_tool_call, record_tool_result, validate_arguments
from .workspace import Entry, InvalidPath, Listing, list_directories
