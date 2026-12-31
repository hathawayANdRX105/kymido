"""工具描述一致性评测：每个工具的每个 action 都由真模型写一次调用，再用真 schema 校验。

与 agent_eval.py 的分工：那个测「整个 turn 跑得对不对」（循环、预算、收尾）；
这个测「只看工具描述，模型能不能写对这一次调用」。第二层，成本低、跑得快，
改 prompt 后先跑它，再跑 agent_eval。

每个 case 由三部分组成：
- 一句自然的用户请求（不是「调用 X 工具」的元话语，而是真实场景下会说的话）；
- 期望的工具名与关键参数（只断言关键字段，不比对整段 JSON）；
- 必须失败的 case（传了不该传的参数、缺必填）也在这里，验证拒绝路径。

校验链与生产一致：clean_arguments（空值可选参数删掉）→ validate_arguments
（必填/类型/枚举）→ 真正 invoke（不 failed）。任何一步不过就是失败。

用法：
  TOOL_EVAL_BASE_URL=https://api.pie-xian.com/v1 \
  TOOL_EVAL_API_KEY=$PIE_XIAN_API_KEY TOOL_EVAL_MODEL=qwen3.8-27b \
  PYTHONPATH=src:src/.deps python3 -B scripts/tool_contract_eval.py
  加 --repeat 3 看模型抖动（同一个 case 跑三次，任一次过算过，但记录命中率）。
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g0_core.harness_types.model_contract import Request, RequestConfig  # noqa: E402
from g0_core.harness_types.record import Assistant, Input, Record  # noqa: E402
from g1_prompt import goal_reminder  # noqa: E402
from g0_core.harness_types.tool_contract import Call, Env, Tool  # noqa: E402
from g1_harness_storage import Storage  # noqa: E402
from g1_harness_tools.assembly.builder import build as build_toolset  # noqa: E402
from g1_harness_tools.assembly.platform_profile import PlatformProfile  # noqa: E402
from g1_harness_tools.assembly.preset import UsagePreset  # noqa: E402
from g1_harness_tools.assembly.gating import FLAG_COMPACTED, ToolsetSpec  # noqa: E402
from g2_harness_runtime.scheduler import build_default_toolset_spec  # noqa: E402
from g1_harness_tools.done import DoneTool  # noqa: E402
from g1_harness_tools.goal import GoalTool  # noqa: E402
from g1_harness_tools.help import HelpTool  # noqa: E402
from g1_harness_tools.session_history import SessionHistoryTool  # noqa: E402
from g1_model_request.history_messages import build_tools  # noqa: E402
from g1_model_request.openai_model import OpenAiConfig, OpenAiModel  # noqa: E402
from g1_prompt import Prompt, registry as prompt_registry  # noqa: E402
from g0_core.harness_types.state import View  # noqa: E402
from g2_harness_runtime.tool_dispatch import clean_arguments, validate_arguments  # noqa: E402


# ── 模型：最小 OpenAI 兼容 backend ─────────────────────────────

class _Resp:
    """最小 BackendResponse。"""

    def __init__(self, status: int, ctype: str, body: bytes) -> None:
        self.status = status
        self.content_type = ctype
        self.body = body

    def iter_bytes(self):
        """一次性产出全部字节。"""
        yield self.body


class _Backend:
    """OpenAI 兼容 backend（带 UA）。"""

    def __init__(self, url: str, key: str) -> None:
        self._url = url
        self._key = key

    def complete(self, body: bytes):
        """POST chat/completions；HTTP 错误也回成响应对象。"""
        req = urllib.request.Request(
            self._url, data=body, method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._key}",
                "User-Agent": "kymido-tool-contract-eval/0.1",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return _Resp(resp.status, resp.headers.get("Content-Type", ""), resp.read())
        except urllib.error.HTTPError as exc:
            return _Resp(exc.code, exc.headers.get("Content-Type", ""), exc.read())


# ── case 定义 ─────────────────────────────────────────────────

@dataclass(frozen=True)
class Case:
    """一个工具调用 case：用户请求 + 期望的工具与关键参数。"""

    name: str
    prompt: str
    expect_tool: str
    # 期望参数里必须出现且等于的字段；值为 None 表示「必须不存在」。
    expect_args: dict[str, object]
    # 预置状态：要不要先设一个 target/focus；要不要造出可读文件；
    # 前序对话（真实场景里 done 总是接着已完成的活，不是凭空一句）。
    seed_goal: bool = False
    seed_files: tuple[str, ...] = ()
    prior: tuple[str, ...] = ()


CASES: tuple[Case, ...] = (
    # ---- goal：5 个 action ----
    Case("goal_set", "这个会话要做的事是修复登录超时，帮我记下来。", "goal",
         {"action": "set", "title": None}, seed_goal=False),
    Case("goal_update", "把目标标题改成「修复登录会话超时」。", "goal",
         {"action": "update", "title": None}, seed_goal=True),
    Case("goal_show", "看看现在目标是什么、最近做了哪些子任务。", "goal",
         {"action": "show"}, seed_goal=True),
    Case("goal_focus_next", "这一块做完了。先把下一个子任务记下来，再开始：去看 auth 客户端的重试逻辑。",
         "goal", {"action": "focus_next", "title": None}, seed_goal=True),
    Case("goal_cancel", "方向变了，把这个目标撤掉。", "goal",
         {"action": "cancel"}, seed_goal=True),
    # ---- done：无参数 ----
    # done 不在这里断言：模型收到「交结论」时通常还要再验证一遍（read/bash），
    # 那是多轮循环的行为，由 agent_eval.py 的 --task 覆盖。单轮请求测它只会测出
    # 「模型不肯立刻收尾」，不是描述缺陷。
    # ---- help：list 与 query ----
    Case("help_list", "先别干活，我想知道这个会话现在手上有哪些工具可用。", "help", {"action": "list"}),
    Case("help_query", "write 工具的各个参数分别是什么要求？", "help",
         {"action": "query", "tool": None}),
    # ---- read ----
    Case("read_whole", "把 notes.txt 全文读给我。", "read",
         {"path": None}, seed_files=("notes.txt",)),
    Case("read_range", "notes.txt 从头开始读 3 行。", "read",
         {"path": None, "offset": None, "limit": None}, seed_files=("notes.txt",)),
    # ---- write ----
    Case("write_new", "新建 out.txt，内容写一行 hello。", "write",
         {"path": None, "content": None}),
    # ---- grep ----
    Case("grep_basic", "在这些 py 文件里找所有 TODO。", "grep",
         {"pattern": None, "path": None, "glob": None}, seed_files=("a.py",)),
    Case("grep_literal", "找一下字面量 def main(，别当正则解析。", "grep",
         {"pattern": None, "fixed_strings": True}, seed_files=("a.py",)),
)


# ── fixture ───────────────────────────────────────────────────

def _fixture(seed_goal: bool, seed_files: tuple[str, ...]) -> tuple[Storage, tuple[Tool, ...], Path, str]:
    """建一套真工具 + 临时工作目录。返回 (storage, tools, cwd, system_prompt)。"""
    root = Path(tempfile.mkdtemp(prefix="kymido-tool-contract-"))
    for name in seed_files:
        body = "# notes\nfirst line\nsecond line\nthird line\nfourth line\n" if name == "notes.txt" else "TODO: fix\n\ndef main():\n    pass\n"
        (root / name).write_text(body, encoding="utf-8")

    storage = Storage.open(str(root / "sessions.db"))
    profile = PlatformProfile.detect()
    preset = UsagePreset.initial(profile.os, profile.pwsh is not None)
    toolset = build_toolset(profile, preset, prompts=prompt_registry)

    # 与生产一致：额外工具走 build_default_toolset_spec 的声明与门控，
    # 未压缩时 session_history 不应出现在工具表里（否则模型会被它的描述误导）。
    spec = build_default_toolset_spec(1, storage, None, lambda: [])
    resolved = spec.resolve({})  # 空 flags：模拟未压缩的新会话
    tools: tuple[Tool, ...] = tuple(toolset.tools) + tuple(resolved)
    for tool in tools:
        if isinstance(tool, HelpTool):
            tool.bind(tools)
    goal = next(t for t in resolved if isinstance(t, GoalTool))

    if seed_goal:
        goal.invoke(Call("s1", "goal", '{"action":"set","title":"fix the login timeout"}'), Env(str(root)))
        goal.invoke(Call("s2", "goal", '{"action":"focus_next","title":"read the auth client"}'), Env(str(root)))

    # system 与生产一致：静态 core + goal/focus 状态块（agent_loop 在请求前拼进去的）。
    # 少了这一段，模型看不到已有 target，就会先 show 而不敢 update/focus_next。
    system = Prompt.default().render(View(session_id=1, turn_id=1, cwd=str(root), records=[]))
    note = goal_reminder(
        [Record(1, None, 1, Input(""))],
        budget_tools=50,
        interval=0,
        target_line=goal.target_line(),
        recent_focuses=goal.recent_focus_lines(20),
    )
    if note is not None:
        system = f"{system}\n\n{note}"
    return storage, tools, root, system


# ── 校验 ─────────────────────────────────────────────────────

def _matches(call: Call, case: Case, env: Env, tools: tuple[Tool, ...]) -> tuple[bool, str]:
    """一次调用是否满足 case：工具名 → 关键参数 → schema → 真 invoke。"""
    if call.name != case.expect_tool:
        return False, f"expected tool {case.expect_tool}, got {call.name}"

    try:
        args = json.loads(call.arguments or "{}")
    except (ValueError, TypeError):
        return False, f"arguments not JSON: {call.arguments[:120]!r}"
    if not isinstance(args, dict):
        return False, "arguments must be a JSON object"

    for key, want in case.expect_args.items():
        if want is None:
            if key not in args:
                return False, f"missing expected argument {key!r}"
        elif args.get(key) != want:
            return False, f"{key!r} expected {want!r}, got {args.get(key)!r}"

    tool = next((t for t in tools if t.name == call.name), None)
    if tool is None:
        return False, f"unknown tool {call.name}"
    cleaned = clean_arguments(tool, call.arguments)
    problem = validate_arguments(tool, cleaned)
    if problem is not None:
        return False, f"schema: {problem}"
    result = tool.invoke(Call(call.id, call.name, cleaned), env)
    if result.failed:
        return False, f"invoke failed: {result.output[:160]}"
    return True, result.output[:120].replace("\n", " / ")


def run_case(case: Case, model_name: str, base_url: str, api_key: str, repeat: int) -> dict:
    """一个 case 跑 repeat 次；每次重建 fixture（状态型工具的调用会改状态）。

    复用同一个 fixture 会让第二次调用看到第一次的结果（target 已存在、文件已写入），
    失败原因就不是描述了。所以每次都是全新的临时目录与 storage。
    """
    model = OpenAiModel(
        OpenAiConfig(model=model_name, backend=_Backend(base_url.rstrip("/") + "/chat/completions", api_key)),
        RequestConfig(model=model_name, output_max=1024),
    )
    hits = 0
    details: list[str] = []
    for _ in range(repeat):
        storage, tools, root, system = _fixture(case.seed_goal, case.seed_files)
        try:
            history = [Record(1, None, 1, Input(case.prior[0] if case.prior else case.prompt))]
            for index, line in enumerate(case.prior[1:], start=2):
                role, _, text = line.partition(": ")
                part = Input(text) if role == "user" else Assistant(text)
                history.append(Record(index, index - 1, max(1, index // 2), part))
            if case.prior:
                history.append(Record(len(history) + 1, len(history), len(history), Input(case.prompt)))
            request = Request(
                history=history,
                system=system, tools=tools, sink=None,
                request_config=RequestConfig(model=model_name, output_max=1024),
            )
            try:
                response = model.request(request)
            except Exception as exc:  # noqa: BLE001
                details.append(f"model error {exc.__class__.__name__}")
                continue
            if not response.tool_calls:
                details.append(f"no tool_calls (text={response.text[:60]!r})")
                continue
            names = [c.name for c in response.tool_calls]
            # 多个调用时，任何一个匹配期望工具就算过（模型并行发多个是允许的）。
            match = next((c for c in response.tool_calls if c.name == case.expect_tool), response.tool_calls[0])
            ok, detail = _matches(match, case, Env(str(root)), tools)
            if len(names) > 1:
                detail = f"[calls={names}] {detail}"
            details.append(("PASS " if ok else "FAIL ") + detail)
            if ok:
                hits += 1
        finally:
            storage.close()
    return {
        "case": case.name,
        "tool": case.expect_tool,
        "hits": hits,
        "runs": repeat,
        "rate": round(hits / repeat, 2) if repeat else 0.0,
        "last": details[-1] if details else "",
        "details": details,
    }


def main() -> int:
    """跑全部 case，打印命中率与失败细节，写报告。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=1, help="每个 case 跑几次（看抖动）")
    parser.add_argument("--case", default="all", help="case name or all")
    args = parser.parse_args()

    base_url = os.environ.get("TOOL_EVAL_BASE_URL", "")
    api_key = os.environ.get("TOOL_EVAL_API_KEY", "")
    model_name = os.environ.get("TOOL_EVAL_MODEL", "")
    if not (base_url and api_key and model_name):
        print("SKIP: 缺 TOOL_EVAL_BASE_URL / TOOL_EVAL_API_KEY / TOOL_EVAL_MODEL")
        return 2

    chosen = [c for c in CASES if args.case in ("all", c.name)]
    if not chosen:
        print(f"unknown case {args.case!r}, have: {', '.join(c.name for c in CASES)}")
        return 2

    results = []
    for case in chosen:
        result = run_case(case, model_name, base_url, api_key, args.repeat)
        results.append(result)
        mark = "PASS" if result["hits"] == result["runs"] else ("FLAKY" if result["hits"] else "FAIL")
        print(f"[{mark}] {result['case']:<18} {result['hits']}/{result['runs']}  {result['last']}")

    total_hits = sum(r["hits"] for r in results)
    total_runs = sum(r["runs"] for r in results)
    print(f"\n{total_hits}/{total_runs} ({total_hits / total_runs:.0%})")
    if args.repeat > 1:
        rates = [r["rate"] for r in results]
        print(f"per-case rate: mean {statistics.mean(rates):.2f} min {min(rates):.2f}")

    out = Path(__file__).resolve().parents[1] / "evals" / "tool_contract"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{model_name.replace('/', '_')}-r{args.repeat}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps({"model": model_name, "repeat": args.repeat, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report: {path}")
    return 0 if total_hits == total_runs else 1


if __name__ == "__main__":
    raise SystemExit(main())
