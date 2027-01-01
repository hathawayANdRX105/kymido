"""端到端真实模型评测：真模型 + 真 Agent 循环 + 真工具 + 真工作目录。

与 scripts/tool_call_eval.py 的区别：那个只看「模型会不会写一个合法调用」，
单次请求、不执行循环；这个让模型真正跑完一个 turn —— 多轮工具调用、focus 预算、
done 收尾全都走真实代码路径，最后用代码评分卡判它做得对不对。

做四件事：
1. 造一个临时工作目录，放几个真文件（含一个失败测试），任务由此而来。
2. 用 Scheduler 同款装配建 Agent（Prompt.default()、build_default_toolset_spec 的工具、
   default_stages 中间件），模型是 OpenAI 兼容真端点。
3. 跑 turn，全程记录：每次请求的 system/tools 大小、每个工具调用与结果、
   focus 预算拒绝、done 的收尾方式、报告落点。
4. 评分卡（纯代码，不调模型）：
   - completed           turn 以 Completed 结束
   - done_called         done 被调用且被接受
   - done_alone          done 是它所在响应里唯一的工具调用
   - report_is_final     最终报告是 Final 记录，且非空
   - no_meta_text        done 同响应正文没有「现在调用 done」这类元话语
   - tool_errors         失败的工具调用数（越少越好，不硬性要求 0）
   - goal_used / focus_used
   - budget_blocks       FocusGuard 拒绝次数
   - waste_calls         read/write 同一 path 重复调用次数（抖动代理指标）
   - tokens_used         上游报告的输入/输出 token（若提供）

用法：
  EVAL_BASE_URL=https://api.pie-xian.com/v1 \
  EVAL_API_KEY=$PIE_XIAN_API_KEY EVAL_MODEL=glm-5.3 \
  PYTHONPATH=src:.deps python3 -B scripts/agent_eval.py --task lint
  或 --task all 跑全部任务。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g0_core.harness_types.context_options import Options  # noqa: E402
from g0_core.harness_types.model_contract import Request, RequestConfig  # noqa: E402
from g0_core.harness_types.record import (  # noqa: E402
    Assistant,
    Completed,
    Control,
    Final,
    FinalMissing,
    Input,
    Observer,
    Record,
    ToolCallPart,
    ToolResultPart,
)
from g0_core.harness_types.tool_contract import Call, Env, Tool  # noqa: E402
from g1_harness_storage import Storage  # noqa: E402
from g1_harness_tools.assembly.builder import build as build_toolset  # noqa: E402
from g1_harness_tools.assembly.platform_profile import PlatformProfile  # noqa: E402
from g1_harness_tools.assembly.preset import UsagePreset  # noqa: E402
from g1_prompt import Prompt  # noqa: E402
from g1_prompt import registry as prompt_registry  # noqa: E402
from g2_harness_runtime.agent_loop import Agent  # noqa: E402
from g2_harness_runtime.scheduler import build_default_toolset_spec  # noqa: E402
from g1_model_request.openai_model import OpenAiConfig, OpenAiModel  # noqa: E402


# ── 任务定义：每个任务是一个真实的小仓库 + 一句话要求 ─────────────────

@dataclass(frozen=True)
class Task:
    """一个端到端任务：搭出工作目录，给出用户请求。"""

    name: str
    prompt: str
    files: dict[str, str]


TASKS: tuple[Task, ...] = (
    Task(
        name="lint",
        prompt="Run the test suite in this directory, fix whatever fails, and tell me what was wrong.",
        files={
            "calc.py": (
                "def add(a, b):\n"
                "    return a - b\n"
                "\n"
                "def mul(a, b):\n"
                "    return a * b\n"
            ),
            "test_calc.py": (
                "from calc import add, mul\n"
                "\n"
                "def test_add():\n"
                "    assert add(2, 3) == 5\n"
                "\n"
                "def test_mul():\n"
                "    assert mul(2, 3) == 6\n"
            ),
        },
    ),
    Task(
        name="rename",
        prompt="Rename the function parse_config to load_config everywhere, update its callers and tests, and check nothing still uses the old name.",
        files={
            "config.py": (
                "def parse_config(path):\n"
                "    return {'path': path}\n"
            ),
            "app.py": (
                "from config import parse_config\n"
                "\n"
                "def main():\n"
                "    return parse_config('app.toml')\n"
            ),
            "test_app.py": (
                "from app import main\n"
                "\n"
                "def test_main():\n"
                "    assert main() == {'path': 'app.toml'}\n"
            ),
        },
    ),
    Task(
        name="chat",
        prompt="What does this project do? One sentence is enough.",
        files={
            "README.md": "# demo\n\nA tiny arithmetic helper used by the billing job.\n",
            "calc.py": "def add(a, b):\n    return a + b\n",
        },
    ),
)


# ── 模型：最小 OpenAI 兼容 backend（stdlib urllib，与其它脚本同法） ─────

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
    """OpenAI 兼容 backend。"""

    def __init__(self, url: str, key: str) -> None:
        self._url = url
        self._key = key

    def complete(self, body: bytes):
        """POST chat/completions；HTTP 错误也回成响应对象。"""
        import urllib.error
        import urllib.request

        req = urllib.request.Request(
            self._url, data=body, method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._key}",
                "User-Agent": "kymido-agent-eval/0.1",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return _Resp(resp.status, resp.headers.get("Content-Type", ""), resp.read())
        except urllib.error.HTTPError as exc:
            return _Resp(exc.code, exc.headers.get("Content-Type", ""), exc.read())


# ── 记录器：把循环里的每一步留下来 ──────────────────────────────

@dataclass
class Trace:
    """一次 turn 的全部可观测行为。"""

    requests: list[dict] = field(default_factory=list)
    deltas: list[tuple[str, str]] = field(default_factory=list)
    tools: list[tuple[str, bool, str]] = field(default_factory=list)
    started: float = 0.0
    elapsed: float = 0.0


class Recorder:
    """Observer 实现：记增量与工具事件。"""

    def __init__(self) -> None:
        self.trace = Trace()

    def on_delta(self, delta) -> None:
        kind, value = delta
        if kind in ("text", "final") and value:
            self.trace.deltas.append((kind, value))

    def on_tool(self, event) -> None:
        kind, payload = event
        if kind == "call":
            self.trace.tools.append((getattr(payload, "name", "?"), True, ""))
        elif kind == "result":
            self.trace.tools.append((getattr(payload, "call_id", "?"), not payload.failed, payload.output[:120]))


class CountingModel:
    """包一层真模型：记录每次请求的 system 与工具数量。"""

    def __init__(self, inner: OpenAiModel, trace: Trace) -> None:
        self._inner = inner
        self._trace = trace

    def request(self, value: Request):
        response = self._inner.request(value)
        self._trace.requests.append({
            "system_bytes": len(value.system.encode()),
            "tools": len(value.tools),
            "history_bytes": len(json.dumps([str(r.part) for r in value.history], ensure_ascii=False).encode()),
            "reminder_bytes": len(value.reminder.encode()) if value.reminder else 0,
            "calls": [c.name for c in response.tool_calls],
            "text": response.text,
            "finish_reason": response.finish_reason,
        })
        return response


# ── 评分卡 ────────────────────────────────────────────────────

META_PHRASES = (
    "calling done", "call done", "现在调用", "calling the done", "done.",
    "我将调用", "i will call", "i'll call",
)


def _meta_text(text: str) -> bool:
    """done 同响应正文是否是「我要调用了」这类元话语，而不是报告本身。"""
    low = text.lower().strip()
    return any(low in phrase or phrase in low for phrase in META_PHRASES) and len(low) < 80


def score(records: list[Record], trace: Trace, reason: object) -> dict:
    """纯代码评分：从记录与轨迹里算指标。"""
    done_calls = [r for r in records if isinstance(r.part, ToolCallPart) and r.part.call.name == "done"]
    finals = [r.part.text for r in records if isinstance(r.part, Final)]
    assistant = [r.part.text for r in records if isinstance(r.part, ToolCallPart) is False and hasattr(r.part, "text")]

    # done 是否单独出现：按每次模型响应判断（不能看相邻记录——不同响应的调用也相邻）。
    batches_with_done = [r["calls"] for r in trace.requests if "done" in r["calls"]]
    done_alone = bool(batches_with_done) and all(batch == ["done"] for batch in batches_with_done)
    done_mixed = [batch for batch in batches_with_done if batch != ["done"]]
    done_rejects = sum(
        1 for part in records
        if isinstance(part.part, ToolResultPart) and not part.part.result.failed
        and "done:" in part.part.result.output and "final report" in part.part.result.output
    )

    paths: dict[str, int] = {}
    for record in records:
        if isinstance(record.part, ToolCallPart) and record.part.call.name in ("read", "write"):
            try:
                args = json.loads(record.part.call.arguments)
            except (ValueError, TypeError):
                continue
            path = args.get("path") if isinstance(args, dict) else None
            if isinstance(path, str):
                paths[path] = paths.get(path, 0) + 1
    waste = sum(count - 1 for count in paths.values() if count > 1)

    goal_calls = [r for r in records if isinstance(r.part, ToolCallPart) and r.part.call.name == "goal"]
    focus_blocks = sum(
        1 for part in records
        if isinstance(part.part, ToolResultPart) and "focus budget exhausted" in part.part.result.output
    )
    tool_failures = sum(1 for part in records if isinstance(part.part, ToolResultPart) and part.part.result.failed)

    report = finals[0] if finals else ""
    same_response = " ".join(text for kind, text in trace.deltas if kind == "final")

    return {
        "completed": isinstance(reason, Completed),
        "final_missing": isinstance(reason, FinalMissing),
        "done_called": bool(done_calls),
        "done_alone": done_alone,
        "done_mixed_batches": done_mixed,
        "report_is_final": bool(report.strip()),
        "report_chars": len(report),
        "no_meta_text": not _meta_text(same_response or report),
        "tool_errors": tool_failures,
        "tool_calls": len([r for r in records if isinstance(r.part, ToolCallPart)]),
        "goal_used": len(goal_calls) > 0,
        "focus_blocks": focus_blocks,
        "waste_calls": waste,
        "elapsed_s": round(trace.elapsed, 1),
        "assistant_texts": len([t for t in assistant if isinstance(t, str)]),
        # 空白正文的 assistant 响应数：本来会落成空消息（已修，这里钉住不复发）。
        "blank_text_responses": sum(1 for r in trace.requests if not (r.get("text") or "").strip()),
    }


def _flat(text: str, limit: int = 240) -> str:
    """把多行文本压成一行（时间线可 grep）。"""
    return " ".join(text.split())[:limit]


def _timeline(records: list[Record]) -> list[str]:
    """整条记录流的一行式摘要：调用带名字与参数，结果带成败与片段。"""
    lines = []
    for record in records:
        part = record.part
        if isinstance(part, ToolCallPart):
            lines.append(f"CALL {part.call.name} {part.call.arguments[:200]}")
        elif isinstance(part, ToolResultPart):
            mark = "ERR" if part.result.failed else "OK "
            lines.append(f"{mark} {_flat(part.result.output)}")
        elif isinstance(part, Final):
            lines.append(f"FINAL[{len(part.text)}] {_flat(part.text, 400)}")
        elif isinstance(part, Assistant):
            lines.append(f"ASST[{len(part.text)}] {_flat(part.text)}")
        elif isinstance(part, Input):
            lines.append(f"USER {_flat(part.text, 120)}")
    return lines


# ── 单任务运行 ────────────────────────────────────────────────

def run_task(task: Task, model_name: str, base_url: str, api_key: str) -> dict:
    """跑一个任务，返回评分与轨迹摘要。"""
    root = Path(tempfile.mkdtemp(prefix=f"kymido-agent-eval-{task.name}-"))
    for name, body in task.files.items():
        (root / name).write_text(body, encoding="utf-8")

    storage = Storage.open(str(root / "sessions.db"))
    trace = Trace()
    recorder = Recorder()
    try:
        prompt = Prompt.default()
        agent = Agent(1)
        agent.storage = storage
        agent.prompt = prompt
        agent.cwd = str(root)
        agent.context_options = Options()
        spec = build_default_toolset_spec(1, storage, Options(), lambda: agent.records)
        profile = PlatformProfile.detect()
        preset = UsagePreset.initial(profile.os, profile.pwsh is not None)
        toolset = build_toolset(profile, preset, prompts=prompt_registry)
        tools: tuple[Tool, ...] = tuple(toolset.tools) + tuple(spec.extra_tools)
        if os.environ.get("NO_DONE") == "1":
            # 实验：屏蔽 done。注意 sent_tools 是 resolve_turn_tools(spec, tools, flags)
            # 重新合并的（spec.extra_tools 又会把 done 加回来），所以 spec 也得改。
            from dataclasses import replace as _dc_replace
            spec = _dc_replace(spec, extra_tools=tuple(t for t in spec.extra_tools if t.name != "done"))
            agent.toolset_spec = spec
            tools = tuple(t for t in tools if t.name != "done")
        for tool in spec.extra_tools:
            if hasattr(tool, "bind"):
                tool.bind(tools)
        agent.toolset_spec = spec

        inner = OpenAiModel(
            OpenAiConfig(model=model_name, backend=_Backend(base_url.rstrip("/") + "/chat/completions", api_key)),
            RequestConfig(model=model_name, output_max=4096),
        )
        counting = CountingModel(inner, trace)
        control = Control(model_config=RequestConfig(model=model_name, output_max=4096))
        trace.started = time.time()
        turn = agent.run_turn(
            counting, tools, task.prompt, Observer(on_delta=recorder.on_delta, on_tool=recorder.on_tool), control, Env(str(root)),
        )
        trace.elapsed = time.time() - trace.started
        tail = _timeline(agent.records)
        return {
            "task": task.name,
            "reason": type(turn.reason).__name__,
            "reason_detail": str(getattr(turn.reason, "message", "") or getattr(turn.reason, "kind", "")),
            "tail": tail,
            "score": score(agent.records, trace, turn.reason),
            "requests": trace.requests,
            "events": [t[0] for t in trace.tools],
            "report": next((r.part.text for r in agent.records if isinstance(r.part, Final)), ""),
        }
    finally:
        storage.close()


def main() -> int:
    """跑指定任务并把报告打到 stdout + evals/agent_eval/。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", default="all", help="task name or all")
    args = parser.parse_args()

    base_url = os.environ.get("EVAL_BASE_URL", "")
    api_key = os.environ.get("EVAL_API_KEY", "")
    model_name = os.environ.get("EVAL_MODEL", "")
    if not (base_url and api_key and model_name):
        print("SKIP: 缺 EVAL_BASE_URL / EVAL_API_KEY / EVAL_MODEL")
        return 2

    chosen = [t for t in TASKS if args.task in ("all", t.name)]
    if not chosen:
        print(f"unknown task {args.task!r}, have: {', '.join(t.name for t in TASKS)}")
        return 2

    results = []
    for task in chosen:
        print(f"\n=== {task.name} ===")
        try:
            result = run_task(task, model_name, base_url, api_key)
        except Exception as exc:  # noqa: BLE001 - 评测不该因单任务崩掉
            import traceback; traceback.print_exc()
            print(f"FAILED: {exc.__class__.__name__}: {exc}")
            results.append({"task": task.name, "error": str(exc)[:300]})
            continue
        results.append(result)
        print(json.dumps(result["score"], ensure_ascii=False, indent=2))
        print(f"reason={result['reason']} detail={result.get('reason_detail')!r} events={len(result['events'])}")
        for line in result.get("tail", []):
            print("  |", line)

    out = Path(__file__).resolve().parents[1] / "evals" / "agent_eval"
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = out / f"{model_name.replace('/', '_')}-{stamp}.json"
    path.write_text(json.dumps({"model": model_name, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nreport: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
