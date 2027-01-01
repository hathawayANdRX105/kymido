"""连续工具调用失败 >= 3 次 → 下一次模型请求带 reminder；成功一次清零。"""

from __future__ import annotations

from g0_core.harness_types.model_contract import ModelCallError, Request, Response
from g0_core.harness_types.record import Completed, Control, Observer
from g0_core.harness_types.tool_contract import Call, Env, Parameters, Result, Risk
from g2_harness_runtime.agent_loop import (
    MAX_CONSECUTIVE_TOOL_FAILURES,
    Agent,
)
from g2_harness_runtime.reminders import reminder_tool_failures


class _ScriptModel:
    """按脚本返回响应；记录请求。"""

    def __init__(self, steps: list[Response]) -> None:
        self.steps = list(steps)
        self.index = 0
        self.requests: list[Request] = []

    def request(self, value: Request) -> Response:
        """记录请求并返回下一步响应；脚本耗尽抛 Failed。"""
        self.requests.append(value)
        if self.index >= len(self.steps):
            raise ModelCallError("Failed")
        step = self.steps[self.index]
        self.index += 1
        return step


class _FailTool:
    """总是失败的工具。"""

    name = "probe"
    description = "fails"
    risk = Risk.READ
    parameters = Parameters()

    def invoke(self, call: Call, env: Env) -> Result:
        """总是失败。"""
        return Result(call.id, "boom", True)


class _OkTool:
    """总是成功的工具。"""

    name = "ok"
    description = "ok"
    risk = Risk.READ
    parameters = Parameters()

    def invoke(self, call: Call, env: Env) -> Result:
        """总是成功。"""
        return Result(call.id, "fine", False)


def _probe(call_id: str, n: int) -> Call:
    """一次 probe 调用（参数不同，避开 LoopGuard 的同签名去重）。"""
    return Call(id=call_id, name="probe", arguments=f'{{"n": {n}}}')


def _complete() -> Call:
    """目标收尾调用：goal(action="done")。"""
    return Call("done", "goal", '{"action":"done"}')


def test_three_consecutive_tool_failures_add_reminder() -> None:
    """连续 3 次失败后，下一次请求带工具失败提醒；成功一次清零后不再带。"""
    assert MAX_CONSECUTIVE_TOOL_FAILURES == 3
    script = _ScriptModel([
        Response("", tool_calls=(_probe("c1", 1),)),
        Response("", tool_calls=(_probe("c2", 2),)),
        Response("", tool_calls=(_probe("c3", 3),)),
        Response("", tool_calls=(Call(id="c4", name="ok", arguments="{}"),)),
        Response("", tool_calls=(_complete(),)),
        Response("report", finish_reason="stop"),
    ])
    agent = Agent(1)
    reason = agent.run(script, [_FailTool(), _OkTool()], "hi", Observer(), Control(), Env("."))
    assert isinstance(reason, Completed)
    # 前三次请求还没触发（第 1 次时为 None）；第 4 次请求（三次失败之后）带 reminder。
    assert script.requests[0].reminder is None
    assert script.requests[1].reminder is None
    assert script.requests[2].reminder is None
    assert script.requests[3].reminder == reminder_tool_failures()
    # 第 4 步成功 → 计数清零 → 第 5 次请求不再带提醒。
    assert script.requests[4].reminder is None


def test_failures_below_threshold_do_not_remind() -> None:
    """两次失败（<3）不带提醒。"""
    # 第 3 轮成功调用 goal(done) → tool_failures 清零，不发工具失败提醒。
    script = _ScriptModel([
        Response("", tool_calls=(_probe("c1", 1),)),
        Response("", tool_calls=(_probe("c2", 2),)),
        Response("", tool_calls=(Call("g1", "goal", '{"action":"set","title":"t"}'),)),
        Response("", tool_calls=(_complete(),)),
        Response("report", finish_reason="stop"),
    ])
    agent = Agent(1)
    reason = agent.run(script, [_FailTool()], "hi", Observer(), Control(), Env("."))
    assert isinstance(reason, Completed)
    # 只有前两次失败：第 3 次请求起才可能有提醒，但这里第 3 轮是 goal 成功、清零。
    assert script.requests[0].reminder is None
    assert script.requests[1].reminder is None
    assert script.requests[2].reminder is None
