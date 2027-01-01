"""g2_harness_runtime —— 嵌入式 Harness 运行时：Agent loop、完成协议、工具调度、Scheduler、Runtime、工作区浏览与调用拦截 pipeline。"""

from . import agent_loop, completion, reminders, runtime, scheduler, tool_dispatch, workspace
from .agent_loop import Agent, AgentError, Turn
from .completion import (
    GOAL_OPEN_HARD_AFTER,
    MAX_EMPTY_REPLY_RETRY,
    MAX_TRANSIENT_RETRIES,
    ReplyVerdict,
    classify_reply,
    has_visible_text,
    is_goal_close,
    prepare_tools,
)
from .reminders import (
    reminder_empty_reply,
    reminder_goal_open,
    reminder_goal_open_hard,
    reminder_tool_failures,
)
from .middleware.contract import CallContext, Rejected, Stage
from .middleware.focus_guard import FocusGuard
from .middleware.loop_guard import LoopGuard
from .middleware.pipeline import default_stages, run_pipeline
from .middleware.risk_guard import RiskGuard
from .runtime import (
    DEFAULT_CONTEXT_WINDOW,
    PreparedTurn,
    Runtime,
    RuntimeConfig,
    Status,
    TurnSlot,
)
from .scheduler import Scheduler, SchedulerError
from .tool_dispatch import dispatch, dispatch_tool_call, record_tool_result, validate_arguments
from .workspace import Entry, InvalidPath, Listing, list_directories
