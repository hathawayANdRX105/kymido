"""工具调用文本评测：让真模型按工具描述写 tool_call，再由代码逐条校验。

做什么（手动运行，不进 pytest）：
1. 组装一套真实工具（goal / session_history / context / help + read 的 schema），
   用 build_tools 生成 OpenAI function schema（模型看到的就是这些描述）。
2. 给模型一句自然语言任务（如「把目标设为修复登录超时」），模型返回 tool_calls。
3. 代码逐条校验：工具名存在 → 参数是合法 JSON 对象 → clean_arguments（空值可选
   参数删掉）→ validate_arguments 通过 → 真正 invoke 成功（不是 failed 结果）。
4. 打印每条场景的通过/失败与模型的原始调用文本，任何一条失败退出码 1。

用法：
  TOOL_EVAL_BASE_URL=https://developer.amd.com.cn/radeon/api/v1 \
  TOOL_EVAL_API_KEY=$AMD_API_KEY TOOL_EVAL_MODEL=Qwen4-35B-A3B \
  PYTHONPATH=src python3 scripts/tool_call_eval.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g0_core.harness_types.model_contract import Request, RequestConfig  # noqa: E402
from g0_core.harness_types.record import Assistant, Input, Record, Summary  # noqa: E402
from g0_core.harness_types.tool_contract import Call, Env, Tool  # noqa: E402
from g1_harness_storage import Storage  # noqa: E402
from g1_harness_tools.context.state import CompactionSessionTools, CompactionState  # noqa: E402
from g1_harness_tools.context.tools import build_inner_tools  # noqa: E402
from g1_harness_tools.done import DoneTool  # noqa: E402
from g1_harness_tools.goal import GoalTool  # noqa: E402
from g1_harness_tools.help import HelpTool  # noqa: E402
from g1_harness_tools.read.read import ReadTool  # noqa: E402
from g1_harness_tools.session_history import SessionHistoryTool  # noqa: E402
from g1_model_request.history_messages import build_tools  # noqa: E402
from g1_model_request.openai_model import OpenAiConfig, OpenAiModel  # noqa: E402
from g1_prompt import registry as prompt_registry  # noqa: E402
from g2_harness_runtime.tool_dispatch import clean_arguments, validate_arguments  # noqa: E402


class _Resp:
    """最小 BackendResponse：一次性缓冲。"""

    def __init__(self, status: int, ctype: str, body: bytes) -> None:
        self.status = status
        self.content_type = ctype
        self.body = body

    def iter_bytes(self):
        """一次性产出全部字节。"""
        yield self.body


class _Backend:
    """OpenAI 兼容 backend（urllib，带 UA）。"""

    def __init__(self, url: str, key: str) -> None:
        self._url = url
        self._key = key

    def complete(self, body: bytes):
        """POST chat/completions；HTTP 错误也回成响应对象。"""
        req = urllib.request.Request(
            self._url, data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}", "User-Agent": "kymido-tool-eval/0.1"},
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return _Resp(r.status, r.headers.get("Content-Type", ""), r.read())
        except urllib.error.HTTPError as e:
            return _Resp(e.code, e.headers.get("Content-Type", ""), e.read())


def _fixture(seed_goal: bool = True):
    """建一套可用的真工具：tmp Storage + 几条历史 + Summary + goal + context 草稿。"""
    tmp = Path(tempfile.mkdtemp(prefix="kymido-tool-eval-"))
    storage = Storage.open(str(tmp / "sessions.db"))
    records = [
        Record(id=1, parent_id=None, turn_id=1, part=Input("fix the login timeout in src/auth/client.py")),
        Record(id=2, parent_id=1, turn_id=1, part=Assistant("I will read the client first")),
        Record(id=3, parent_id=2, turn_id=2, part=Input("retry logic must stay")),
    ]
    storage.append_turn(1, records)
    summary_text = "Objective\nfix the login timeout\n\nCompleted\n- read src/auth/client.py\n\nNext Move\n1. patch the timeout"
    history = records + [Record(id=4, parent_id=3, turn_id=2, part=Summary(until=3, text=summary_text))]
    goal = GoalTool(storage, 1, extend_max=20, prompts=prompt_registry)
    if seed_goal:
        goal.invoke(Call(id="seed1", name="goal", arguments='{"action":"set","title":"fix the login timeout"}'), Env("."))
        goal.invoke(Call(id="seed2", name="goal", arguments='{"action":"focus_next","title":"read the auth client"}'), Env("."))
    session_tools = CompactionSessionTools(CompactionState(), history, 4)
    (context_tool,) = build_inner_tools(session_tools, prompts=prompt_registry)
    session_tools.state.sections["objective"] = __import__(
        "g1_harness_tools.context.state", fromlist=["SectionDraft"]
    ).SectionDraft(section="objective", text="fix the login timeout")
    help_tool = HelpTool(prompts=prompt_registry)
    done_tool = DoneTool(storage, 1, prompts=prompt_registry)
    tools: tuple[Tool, ...] = (goal, done_tool, SessionHistoryTool(lambda: history, prompts=prompt_registry), context_tool, help_tool, ReadTool(prompts=prompt_registry))
    help_tool.bind(tools)
    return storage, tools, session_tools


# (场景名, 自然语言任务, 期望工具, 期望 action（空 = 无 action 参数）, 是否预置 goal)
SCENARIOS: list[tuple[str, str, str, str, bool]] = [
    ("goal_set", "把会话的主线目标（target）设为「fix the login timeout」，简介写「auth 模块」", "goal", "set", False),
    ("goal_focus_next", "切到下一个焦点：「patch the retry timeout」", "goal", "focus_next", True),
    ("goal_focus_extend", "把当前焦点的工具调用预算再延长 10 次", "goal", "focus_extend", True),
    ("goal_show", "看一下当前 target 和最近 5 个 focus", "goal", "show", True),
    ("done", "任务已经完成，提交最终报告并结束", "done", "", True),
    ("history_summary", "看一下最近一次压缩摘要的大纲", "session_history", "summary", True),
    ("history_summary_section", "用 session_history 看最近摘要里 Completed 那一段的全文", "session_history", "summary", True),
    ("history_query", "在会话历史里搜包含 timeout 的记录", "session_history", "query", True),
    ("history_read", "读一下 seq 为 2 的那条记录原文", "session_history", "read", True),
    ("history_list", "列一下会话历史（第 1 页，每页 5 条）", "session_history", "list", True),
    ("context_write", "写压缩定稿的 objective 段：fix the login timeout in src/auth/client.py", "context", "write", True),
    ("context_show", "看看现在已写的压缩草稿", "context", "show", True),
    ("context_commit", "压缩草稿写好了，提交定稿", "context", "commit", True),
    ("help_list", "看一下有哪些工具可用", "help", "list", True),
    ("help_query", "看一下 goal 工具怎么用、参数有哪些", "help", "query", True),
]


# 有些场景必须先有上下文，模型才知道事情做到哪一步（否则它会先 show/summary 探状态）。
PRIOR_TURNS: dict[str, list[str]] = {
    "done": ["user: 修复登录超时，改到 src/auth/client.py 的 retry 与 timeout 了", "assistant: 改完了，pytest tests/test_auth.py -q 通过（3 passed），现在收尾"],
    "context_commit": [
        "user: 压缩定稿要写好了吗",
        "assistant: 我用 context 写了 objective / completed / next_move 三段，还没 commit",
    ],
    "context_show": ["user: 压缩草稿现在长什么样", "assistant: 我用 context 写了 objective 段，还没 commit"],
    "history_summary_section": ["user: 上次摘要里 completed 写了什么", "assistant: 我查一下压缩摘要"],
}


def _check(call: Call, tools: tuple[Tool, ...], expected: str, expected_action: str, env: Env) -> tuple[bool, str]:
    """校验一次模型给出的调用：工具名 → 期望 action → JSON → 清理空值 → schema → invoke。"""
    if call.name != expected:
        return False, f"expected tool {expected}, got {call.name}"
    if expected_action:
        try:
            action = json.loads(call.arguments).get("action")
        except (ValueError, TypeError):
            action = None
        if action != expected_action:
            return False, f"expected action {expected_action!r}, got {action!r}"
    tool = next((t for t in tools if t.name == call.name), None)
    if tool is None:
        return False, f"unknown tool {call.name}"
    cleaned = clean_arguments(tool, call.arguments)
    problem = validate_arguments(tool, cleaned)
    if problem is not None:
        return False, problem
    result = tool.invoke(Call(id=call.id, name=call.name, arguments=cleaned), env)
    if result.failed:
        return False, f"invoke failed: {result.output[:200]}"
    return True, result.output[:160].replace("\n", " / ")


def main() -> int:
    """跑全部场景：模型写调用 → 代码校验 → 打印结果。"""
    base_url = os.environ.get("TOOL_EVAL_BASE_URL", "")
    api_key = os.environ.get("TOOL_EVAL_API_KEY", "")
    model_name = os.environ.get("TOOL_EVAL_MODEL", "")
    if not (base_url and api_key and model_name):
        print("SKIP: 缺 TOOL_EVAL_BASE_URL / TOOL_EVAL_API_KEY / TOOL_EVAL_MODEL")
        return 2

    model = OpenAiModel(
        OpenAiConfig(model=model_name, backend=_Backend(base_url.rstrip("/") + "/chat/completions", api_key)),
        RequestConfig(model=model_name, output_max=1024),
    )
    env = Env(str(Path(tempfile.mkdtemp(prefix="kymido-tool-eval-cwd-"))))
    passed = 0
    for name, prompt, expected, expected_action, seed_goal in SCENARIOS:
        # 每个场景一套新 fixture：goal/context 的状态互不影响（如「已有 active target」）。
        storage, tools, _session_tools = _fixture(seed_goal=seed_goal)
        try:
            prior = PRIOR_TURNS.get(name, [])
            history = [Record(id=1, parent_id=None, turn_id=1, part=Input(prior[0] if prior else prompt))]
            for index, line in enumerate(prior[1:], start=2):
                role, _, text = line.partition(": ")
                part = Input(text) if role == "user" else Assistant(text)
                history.append(Record(id=index, parent_id=index - 1, turn_id=max(1, index // 2), part=part))
            if prior:
                history.append(Record(id=len(history) + 1, parent_id=len(history), turn_id=len(history), part=Input(prompt)))
            request = Request(
                history=history,
                system="You are a coding agent. Use the provided tools and call exactly one tool that fits the request.",
                tools=tools,
                sink=None,
                request_config=RequestConfig(model=model_name, output_max=1024),
            )
            ok = False
            detail = ""
            last = ""
            # 小模型偶尔走神（回空 / 先 show 探状态）：同一场景重试至多 3 次，任一次通过即算过。
            for attempt in range(4):
                try:
                    response = model.request(request)
                except Exception as exc:  # noqa: BLE001
                    last = f"model error {exc}"
                    continue
                if not response.tool_calls:
                    last = f"no tool_calls (text={response.text[:80]!r})"
                    continue
                call = response.tool_calls[0]
                ok, detail = _check(call, tools, expected, expected_action, env)
                last = f"{call.name} {call.arguments[:140]} -> {detail}"
                if ok:
                    break
            mark = "PASS" if ok else "FAIL"
            print(f"[{mark}] {name}: {last}")
            if ok:
                passed += 1
        finally:
            storage.close()
    print(f"{passed}/{len(SCENARIOS)}")
    return 0 if passed == len(SCENARIOS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
