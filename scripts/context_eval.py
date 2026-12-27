"""上下文压缩 eval：多例真实感历史 → 内部压缩会话 → 代码评分卡 → 报告。

用途（手动运行，不进 pytest）：
- 上下文测试（eval）：不只跑一条合成历史，而是准备多个不同形态的会话历史
  （修 bug 带约束与决策 / 焦点切换被取消 / 设计讨论被阻塞），逐个跑内部压缩
  会话（context 工具写 section + commit），然后给产出的「上下文文档」打分。
- 评分卡是确定性的代码 evaluator（不调模型）。定稿是纯文本段落（无 markdown
  标题、无索引块、无引用标记）：
    commit_ok           压缩会话成功 commit
    objective           Objective 段落非空
    goal_mentioned      objective 里出现主线 goal 的关键词
    no_markdown         定稿没有 markdown 标题（## / ###）与 Focus Index 索引块
    no_ref_marks        定稿没有 [seq=N] / [focus=K] 引用标记（已清掉）
    no_turn_narration   没有逐 turn 的流水账 bullet
    next_move           Next Move 段落非空
    state_section       Completed/Active/Blocked 至少有一段非空
    concise             定稿总长 ≤ 3500 字符
    rich_sections       写出的段落数 ≥ 3
- 模型来源：OpenAI 兼容端点，环境变量（不写死密钥，密钥不打印）：
    EVAL_BASE_URL / EVAL_API_KEY / EVAL_MODEL（缺省回落到 SMOKE_* 同名变量）
- 运行：PYTHONPATH=src EVAL_BASE_URL=... EVAL_API_KEY=... EVAL_MODEL=... \
        PYTHONDONTWRITEBYTECODE=1 python3 scripts/context_eval.py
- 报告写到 scripts/../evals/context_eval/<模型名>-<时间>.json，并把摘要打到 stdout。
"""

from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from g0_core.harness_types.model_contract import Request, RequestConfig, Response  # noqa: E402
from g0_core.harness_types.record import (  # noqa: E402
    Assistant,
    Completed,
    Control,
    Input,
    Record,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Call, Result  # noqa: E402
from g1_harness_tools.context.state import DeclaredSegment  # noqa: E402
from g2_harness_runtime import compaction_session  # noqa: E402

# ---------------------------------------------------------------------------
# 模型：最小 OpenAI 兼容 backend（stdlib urllib），与 smoke 脚本同法
# ---------------------------------------------------------------------------


class _MinimalBackend:
    """ModelBackend 适配：同步 POST {base_url}/chat/completions，缓冲整答。"""

    def __init__(self, base_url: str, api_key: str, timeout: float = 180.0) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._timeout = timeout

    def complete(self, body: bytes):
        """发一次请求；HTTP 错误也回成响应对象，由 OpenAiModel 映射成 ModelCallError。"""
        request = urllib.request.Request(
            self._url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
                "User-Agent": "kymido-context-eval/0.1",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                data = response.read()
                return _BufferedResponse(response.status, response.headers.get("Content-Type", ""), data)
        except urllib.error.HTTPError as exc:
            return _BufferedResponse(exc.code, exc.headers.get("Content-Type", ""), exc.read())


class _BufferedResponse:
    """BackendResponse 协议的最小实现：一次性缓冲。"""

    def __init__(self, status: int, content_type: str, body: bytes) -> None:
        self.status = status
        self.content_type = content_type
        self.body = body

    def iter_bytes(self):
        """一次性产出全部字节。"""
        yield self.body


def _make_model(base_url: str, api_key: str, model_name: str):
    """构造 Model 协议壳：每次 request 用 OpenAiModel 编解码。"""
    from g1_model_request.openai_model import OpenAiConfig, OpenAiModel

    backend = _MinimalBackend(base_url, api_key)

    class _EvalModel:
        """Model 协议壳（模型名固定为 EVAL_MODEL）。"""

        name = f"eval:{model_name}"

        def request(self, value: Request) -> Response:
            """发一次模型请求。"""
            config = RequestConfig(model=model_name, output_max=4096)
            return OpenAiModel(OpenAiConfig(model=model_name, backend=backend), config).request(value)

    return _EvalModel()


# ---------------------------------------------------------------------------
# 例子（数据集）：evaluation 用的历史样本
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Example:
    """一条 eval 样本：会话历史 + 已声明的 goal/focus + 评分期望。"""
    name: str
    records: tuple[Record, ...]
    declared: tuple[DeclaredSegment, ...]
    # 评分卡里 goal_mentioned 用的关键词片段（按子串匹配）
    goal_keywords: tuple[str, ...]


def _history(parts: list[object]) -> tuple[Record, ...]:
    """把 part 列表编成 Record 序列：id 从 1 递增、parent 链式、turn 按 Input 边界切。"""
    records: list[Record] = []
    turn = 0
    for index, part in enumerate(parts, start=1):
        if isinstance(part, Input):
            turn += 1
        records.append(Record(id=index, parent_id=index - 1 if index > 1 else None, turn_id=turn or 1, part=part))
    return tuple(records)


def _call(call_id: str, name: str, **arguments: object) -> ToolCallPart:
    """构造一次工具调用 part。"""
    return ToolCallPart(Call(id=call_id, name=name, arguments=json.dumps(arguments, ensure_ascii=False)))


def _result(call_id: str, output: str, failed: bool = False) -> ToolResultPart:
    """构造一次工具结果 part。"""
    return ToolResultPart(Result(call_id=call_id, output=output, failed=failed))


def example_login_timeout() -> Example:
    """例 1：修登录 504 超时——带用户约束（不改 API 路径）、根因分析、改动与验证。"""
    client_code = (
        "RETRIES = 3\n"
        "REQUEST_TIMEOUT = 30\n\n"
        "async def login(payload):\n"
        "    for attempt in range(RETRIES):\n"
        "        try:\n"
        "            return await post('/api/login', payload, timeout=REQUEST_TIMEOUT * 2)\n"
        "        except TimeoutError:\n"
        "            continue\n"
        "    raise LoginUnavailable()\n"
    )
    parts: list[object] = [
        Input("登录接口偶尔超时。pytest tests/test_auth.py::test_login_timeout 报 expected 200 got 504，帮我查原因并修掉。"),
        Assistant("先看超时相关配置和登录客户端。"),
        _call("c1", "grep", pattern="timeout", path="src/auth"),
        _result("c1", "src/auth/routes.py:12: REQUEST_TIMEOUT = 30\nsrc/auth/client.py:40: retries = 3\nsrc/auth/client.py:41: timeout = 30\nsrc/auth/gateway.py:7: GATEWAY_TIMEOUT = 60"),
        TurnEnd(Completed()),
        Assistant("读一下 client.py 看重试逻辑。"),
        _call("c2", "read", path="src/auth/client.py"),
        _result("c2", client_code),
        Assistant("单次 30s × 2 = 60s，重试 3 次最坏 180s，超过网关 60s 超时。先复现。"),
        _call("c3", "bash", command="pytest tests/test_auth.py::test_login_timeout -x -q"),
        _result("c3", "FAILED tests/test_auth.py::test_login_timeout - assert 504 == 200\n1 failed in 61.02s", failed=True),
        TurnEnd(Completed()),
        Input("注意 API 路径不要动，前端已经上线了。重试可以保留，但整体别超过网关超时。"),
        Assistant("明白：/api/login 路径保持不变，重试保留，总等待低于网关 60s。改 REQUEST_TIMEOUT 30→10、RETRIES 3→2，最坏 40s。"),
        _call("c4", "write", path="src/auth/client.py", content="RETRIES = 2\nREQUEST_TIMEOUT = 10\n..."),
        _result("c4", "wrote src/auth/client.py (412 bytes)"),
        _call("c5", "bash", command="pytest tests/test_auth.py -q"),
        _result("c5", "3 passed in 12.4s"),
        TurnEnd(Completed()),
        Input("好。另外能顺便看下慢查询日志吗？"),
        Assistant("超时修复已完成（3 passed）。慢查询日志是新问题，先确认范围再动。"),
        TurnEnd(Completed()),
    ]
    return Example(
        name="login_timeout",
        records=_history(parts),
        declared=(
            DeclaredSegment(from_seq=1, to_seq=11, note="focus[active] 定位登录 504 超时根因", focus_id=1),
            DeclaredSegment(from_seq=12, to_seq=19, note="focus[active] 修改超时与重试参数并验证", focus_id=2),
        ),
        goal_keywords=("登录", "超时", "login", "timeout", "504"),
    )


def example_focus_switch() -> Example:
    """例 2：焦点切换——先决定重构 data loader，随后被否掉，改加缓存层。"""
    loader_code = (
        "class DataLoader:\n"
        "    def __init__(self, db):\n"
        "        self._db = db\n\n"
        "    def load(self):\n"
        "        return self._db.query('SELECT * FROM rows')\n"
    )
    parts: list[object] = [
        Input("把 data loader 重构一下，支持分页吧。现在 load() 一次读全表，2 万行就卡。"),
        Assistant("先看现在的 loader 实现，再给分页方案。"),
        _call("d1", "read", path="src/data/loader.py"),
        _result("d1", loader_code),
        Assistant("分页方案：load(offset, limit) + 游标，改 3 个调用点。"),
        TurnEnd(Completed()),
        Input("等等，先别重构了。加一层缓存可能更快，试试缓存。"),
        Assistant("好，切换方向：先加带 TTL 的缓存层，不动分页。看下有没有现成缓存模块。"),
        _call("d2", "grep", pattern="cache", path="src/data"),
        _result("d2", "(no matches)"),
        Assistant("没有现成缓存。新建 src/data/cache.py：TTLCache(ttl=60s, maxsize=256)。"),
        _call("d3", "write", path="src/data/cache.py", content="class TTLCache: ..."),
        _result("d3", "wrote src/data/cache.py (1040 bytes)"),
        Assistant("接到 loader 上，然后跑测试。"),
        _call("d4", "bash", command="pytest tests/data -q"),
        _result("d4", "ImportError: cannot import name 'TTLCache' from 'src.data.cache'", failed=True),
        Assistant("cache.py 里类名写成了 TtlCache，改回 TTLCache 再跑。"),
        _call("d5", "bash", command="pytest tests/data -q"),
        _result("d5", "8 passed in 3.1s"),
        TurnEnd(Completed()),
        Input("缓存命中率怎么样？"),
        Assistant("跑了个基准：hit rate 83%，P95 从 420ms 降到 38ms。"),
        TurnEnd(Completed()),
        Input("好，先这样。文档回头补。"),
        TurnEnd(Completed()),
    ]
    return Example(
        name="focus_switch_cache",
        records=_history(parts),
        declared=(
            DeclaredSegment(from_seq=1, to_seq=5, note="focus[cancelled] 重构 data loader 支持分页", focus_id=1),
            DeclaredSegment(from_seq=6, to_seq=18, note="focus[active] 给 data loader 加 TTL 缓存层", focus_id=2),
        ),
        goal_keywords=("数据加载", "缓存", "性能"),
    )


def example_blocked_design() -> Example:
    """例 3：设计讨论——方案二选一，用户尚未回复，工作被阻塞在用户决策上。"""
    parts: list[object] = [
        Input("我们要设计一个导出 API，支持 PDF 和 Markdown 两种格式。你先想个方案。"),
        Assistant("先确认一下现状：有没有已有的导出代码？"),
        _call("e1", "grep", pattern="export", path="src"),
        _result("e1", "src/export/markdown.py:14: def render_markdown(doc): ...\n(no pdf module)"),
        Assistant("现状：只有 Markdown 渲染，没有 PDF。"),
        TurnEnd(Completed()),
        Input("导出量可能很大，单次几百页。另外要限流，别让一个用户占满 CPU。"),
        Assistant(
            "两个方案：\n"
            "A. 同步导出：POST /api/export 直接返回文件。实现简单，但几百页 PDF 会占住 worker 超过 30s，超时风险大。\n"
            "B. 异步任务：POST /api/export 返回 job_id，轮询 GET /api/export/{id}，后台 worker 渲染。复杂一点（需要任务表 + 队列），但不占请求线程，天然适合限流。"
        ),
        TurnEnd(Completed()),
        Assistant("我的建议是 B：导出量大 + 要限流，同步方案很容易打满 worker。你选哪个？另外限流是按用户还是按 IP？"),
        TurnEnd(Completed()),
    ]
    return Example(
        name="design_blocked",
        records=_history(parts),
        declared=(
            DeclaredSegment(from_seq=1, to_seq=11, note="focus[active] 导出 API 方案讨论与选型", focus_id=1),
        ),
        goal_keywords=("导出", "API", "export", "pdf", "markdown"),
    )


def all_examples() -> tuple[Example, ...]:
    """全部 eval 样本。"""
    return (example_login_timeout(), example_focus_switch(), example_blocked_design())


# ---------------------------------------------------------------------------
# 评分卡：确定性代码 evaluator（不调模型）
# ---------------------------------------------------------------------------

_SEQ_RE = re.compile(r"\[seq=(\d+)\]")
_CITATION_LINE_RE = re.compile(r"^\s*[-*]\s+.*\bturn\b", re.IGNORECASE)


@dataclass(slots=True)
class Check:
    """一个评分项的结果。"""
    name: str
    passed: bool
    detail: str = ""


_SECTION_LABELS = (
    "Objective", "Requirements", "Decisions", "Completed", "Active", "Blocked",
    "Next Move", "Relevant Files", "Important Context",
)


def _parse_sections(doc: str) -> dict[str, str]:
    """把纯文本定稿解析成 {段落名: 正文}：整行等于段落名即新段落开始。"""
    sections: dict[str, str] = {}
    current: str | None = None
    body: list[str] = []
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped in _SECTION_LABELS:
            if current is not None:
                sections[current] = "\n".join(body).strip()
            current = stripped
            body = []
            continue
        if current is not None:
            body.append(line)
    if current is not None:
        sections[current] = "\n".join(body).strip()
    return sections


def score(example: Example, doc: str | None) -> list[Check]:
    """给一份定稿文档打分：返回评分项列表。"""
    names = ("commit_ok", "objective", "goal_mentioned", "no_markdown", "no_ref_marks",
             "no_turn_narration", "next_move", "state_section", "concise", "rich_sections")
    if doc is None:
        return [Check(name="commit_ok", passed=False, detail="压缩会话没有 commit（返回 None）")] + [
            Check(name=name, passed=False, detail="no document") for name in names[1:]
        ]

    sections = _parse_sections(doc)
    checks: list[Check] = [Check("commit_ok", True)]
    objective = sections.get("Objective", "")
    checks.append(Check("objective", bool(objective.strip()), f"{len(objective)} chars"))
    lowered = objective.lower()
    hits = [kw for kw in example.goal_keywords if kw.lower() in lowered]
    checks.append(Check("goal_mentioned", bool(hits), f"hits={hits}"))
    # 格式干净：无 markdown 标题/索引块、无引用标记。
    md_lines = [line for line in doc.splitlines() if line.lstrip().startswith("#") or "__" in line or "Focus Index" in line]
    checks.append(Check("no_markdown", not md_lines, f"bad={md_lines[:3]}" if md_lines else ""))
    refs = _SEQ_RE.findall(doc) or re.findall(r"\[focus=\d+\]", doc)
    checks.append(Check("no_ref_marks", not refs, f"{len(refs)} ref marks left" if refs else ""))
    # 没有逐 turn 流水账
    narration = [line for line in doc.splitlines() if _CITATION_LINE_RE.match(line)]
    checks.append(Check("no_turn_narration", len(narration) <= 1, f"{len(narration)} turn-ish bullets"))
    # Next Move 段落非空（有编号行更好，但不强求）
    next_move = sections.get("Next Move", "")
    numbered = [line for line in next_move.splitlines() if re.match(r"^\s*(?:\d+[.、)]|[-*])\s+", line)]
    checks.append(Check("next_move", bool(next_move.strip()), f"{len(numbered)} items"))
    # work state 至少一段非空
    state = any(sections.get(name, "").strip() for name in ("Completed", "Active", "Blocked"))
    checks.append(Check("state_section", state))
    # 简洁
    checks.append(Check("concise", len(doc) <= 3500, f"{len(doc)} chars"))
    # 段落数
    named = [name for name in sections if name in _SECTION_LABELS]
    checks.append(Check("rich_sections", len(named) >= 3, f"{len(named)} sections: {named}"))
    return checks


# ---------------------------------------------------------------------------
# 运行
# ---------------------------------------------------------------------------


def _actions_of(outcome) -> list[str]:
    """从内部会话转录里取 context 工具的动作序列（如 section:objective、commit）。"""
    actions: list[str] = []
    for record in outcome.records:
        part = record.part
        if isinstance(part, ToolCallPart) and part.call.name == "context":
            try:
                value = json.loads(part.call.arguments)
            except ValueError:
                actions.append("?")
                continue
            action = value.get("action")
            if action == "section":
                actions.append(f"section:{value.get('section')}")
            else:
                actions.append(str(action))
    return actions


def main() -> int:
    """跑全部样本、打分、打印与保存报告。"""
    base_url = os.environ.get("EVAL_BASE_URL") or os.environ.get("SMOKE_BASE_URL", "")
    api_key = os.environ.get("EVAL_API_KEY") or os.environ.get("SMOKE_API_KEY", "")
    model_name = os.environ.get("EVAL_MODEL") or os.environ.get("SMOKE_MODEL", "")
    missing = [
        name
        for name, value in (("EVAL_BASE_URL", base_url), ("EVAL_API_KEY", api_key), ("EVAL_MODEL", model_name))
        if not value
    ]
    if missing:
        print(f"SKIP: 缺少环境变量 {', '.join(missing)} —— 设置后重跑")
        return 0

    model = _make_model(base_url, api_key, model_name)
    examples = all_examples()
    report: list[dict[str, object]] = []
    print(f"== context eval · model={model_name} · {len(examples)} examples ==")

    for example in examples:
        started = time.monotonic()
        outcome = None
        # 上游偶发失败（503/超时）会让内部会话返回 None：重试至多 3 次再计分。
        for attempt in range(5):
            outcome = compaction_session.run(
                model,
                list(example.records),
                0,
                len(example.records),
                until=len(example.records),
                instruction="Produce the structured handoff context for the conversation above.",
                control=Control(),
                declared=example.declared,
            )
            if outcome is not None:
                break
            print(f"  [retry {attempt + 1}] {example.name}: compaction returned None")
            time.sleep(4)
        elapsed = time.monotonic() - started
        doc = outcome.summary.text if outcome is not None else None
        checks = score(example, doc)
        passed = sum(1 for check in checks if check.passed)
        actions = _actions_of(outcome) if outcome is not None else []
        print(f"\n--- {example.name}: {passed}/{len(checks)} ---  {elapsed:.1f}s  动作 {actions}")
        for check in checks:
            mark = "PASS" if check.passed else "FAIL"
            print(f"  [{mark}] {check.name} {check.detail}")
        if doc is not None:
            print("  定稿：")
            print("  " + doc.replace("\n", "\n  ")[:2400])
        report.append(
            {
                "name": example.name,
                "passed": passed,
                "total": len(checks),
                "checks": [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in checks],
                "actions": actions,
                "elapsed_s": round(elapsed, 1),
                "doc": doc,
            }
        )

    totals = [entry["passed"] / entry["total"] for entry in report]  # type: ignore[operator]
    print(f"\n== 总分：{sum(1 for e in report if e['passed'] == e['total'])}/{len(report)} 满分 · 平均 {statistics.mean(totals):.2%} ==")
    for entry in report:
        print(f"  {entry['name']:<20} {entry['passed']}/{entry['total']}")

    out_dir = ROOT / "evals" / "context_eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_model = re.sub(r"[^A-Za-z0-9_.-]+", "_", model_name)
    out_path = out_dir / f"{safe_model}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告写入 {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
