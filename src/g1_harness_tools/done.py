"""`done` 工具：结束会话的显式声明——关闭 active goal/focus，定稿最终报告。

它是唯一的完成调用：模型想停下时必须主动调用它（纯文本永远不算结束）。
- 无参数、无门控，常驻工具表；
- 调用它 = 结束这次响应：最终报告是同响应的正文，done 必须是该响应唯一的工具调用；
- 有 active 的 goal/focus 时顺带收尾（写 done 行），没有也不报错——简单对话直接 done。

`goal` 工具只做工作追踪（target / focus 的声明与切换），不再有 done 动作；
完成协议识别在 g2_harness_runtime.completion（`is_completion_call` 认这个名字）。
"""

from __future__ import annotations

from typing import Any

from g0_core.harness_types.prompt_contract import PromptCatalog
from g0_core.harness_types.tool_contract import Call, Env, Parameters, Result, Risk
from g1_harness_tools.common.results import make_result
from g1_harness_tools.goal import GoalTool

DONE_NAME = "done"


class DoneTool:
    """结束会话的显式声明：收尾 active target/focus 并返回回执；无参数、常驻。"""

    name = DONE_NAME
    risk = Risk.WRITE
    parameters = Parameters()

    def __init__(self, storage: Any, agent_id: int, head: Any = None, *, prompts: PromptCatalog) -> None:
        """storage 提供 goal/focus 行的读写；head 是活 head 回调（同 GoalTool）；
        `prompts` 是消费端注入的提示目录（描述文本在 prompts/tools/done.md）。"""
        self._storage = storage
        self._agent_id = agent_id
        self._head_fn = head
        self._prompts = prompts

    @property
    def description(self) -> str:
        """工具描述（prompts/tools/done.md，取用时读、reload 生效）。"""
        return self._prompts.text("tools/done")

    def invoke(self, call: Call, env: Env) -> Result:
        """收尾 active goal/focus 并返回回执；没有 active 时也成功（简单对话直接 done）。"""
        del env  # 无 cwd 依赖
        goal = GoalTool(self._storage, self._agent_id, head=self._head_fn, prompts=self._prompts)
        return make_result(call, goal.close_active())
