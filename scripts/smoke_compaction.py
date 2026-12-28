"""内部压缩会话冒烟脚本：用真实模型跑通 compact_if_needed 全链路（手动运行，不进 pytest）。

用途（中文说明）：
- 验证「压缩会话链路」在真实模型下端到端可用：合成历史 → 窗口占比超阈 →
  compact_if_needed 升级到 S3 → 内部会话（模型通过 context 白名单工具写摘要、
  分段、条目，最后 commit 握手）→ 检查点与 segments 落库 → session_history 可查。
- 模型来源：OpenAI 兼容端点，全部从环境变量读取（不写死密钥，密钥不打印）：
    SMOKE_BASE_URL  例如 https://api.pie-xian.com/v1（必填）
    SMOKE_API_KEY   Bearer 密钥（必填）
    SMOKE_MODEL     模型名（必填）
  任一缺失时打印 SKIP 提示并退出（退出码 0，不算失败）。
- 运行：PYTHONPATH=src python3 scripts/smoke_compaction.py

脚本断言/打印：压缩前后 token 估算、内部会话轮数、context 工具调用序列、
最终 Summary 检查点文本、segments 表行、session_history overview 的输出。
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

from g0_core.harness_types.context_options import Options  # noqa: E402
from g0_core.harness_types.model_contract import ModelCallError, Request, RequestConfig, Response  # noqa: E402
from g0_core.harness_types.record import Assistant, Completed, Control, Input, Record, Summary, ToolCallPart, ToolResultPart, TurnEnd  # noqa: E402
from g0_core.harness_types.tool_contract import Call, Env, Result  # noqa: E402
from g1_harness_context import last_summary  # noqa: E402
from g1_harness_context.compaction import compact_if_needed  # noqa: E402
from g1_harness_context.stage0_budget import estimate_visible_tokens  # noqa: E402
from g1_harness_storage import Storage  # noqa: E402
from g1_harness_tools.session_history import SessionHistoryTool  # noqa: E402
from g2_harness_runtime.agent_loop import Agent, _load_declared_segments  # noqa: E402
from g2_harness_runtime.middleware.contract import CallContext  # noqa: E402
from g1_prompt import registry as prompt_registry


# ---- 最小 OpenAI 兼容 client（stdlib urllib，接 g0_core 的 Model 协议） ----

class _MinimalBackend:
    """ModelBackend 适配：urllib 同步 POST {base_url}/chat/completions，缓冲整答。"""

    def __init__(self, base_url: str, api_key: str, timeout: float = 120.0) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._timeout = timeout

    def complete(self, body: bytes):
        request = urllib.request.Request(
            self._url,
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._api_key}",
                     "User-Agent": "kymido-smoke/0.1"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                status = response.status
                content_type = response.headers.get("Content-Type", "")
                data = response.read()
                # 非流式更简单：请求体由 OpenAiModel 编码为 stream=true，这里统一按 SSE 缓冲读回
                # 也可以直接缓冲全部字节交给 parse_response。
                chunks: list[bytes] = []
                remaining = data
                chunks.append(remaining)
                return _BufferedResponse(status, content_type, b"".join(chunks))
        except urllib.error.HTTPError as exc:
            status = exc.code
            content_type = exc.headers.get("Content-Type", "")
            return _BufferedResponse(status, content_type, exc.read())
        except Exception as exc:  # noqa: BLE001 - 传输层错误统一映射
            raise ModelCallError("ReadFailed", str(exc)) from exc


class _BufferedResponse:
    """BackendResponse 协议的最小实现：一次性缓冲。"""

    def __init__(self, status: int, content_type: str, body: bytes) -> None:
        self.status = status
        self.content_type = content_type
        self.body = body
        self._sent = False

    def iter_bytes(self):
        if not self._sent:
            self._sent = True
            yield self.body


# ---- 合成历史：10+ turn，含大文本与工具调用往返 ----

def _synthetic_history(agent: Agent) -> None:
    """12 个 turn：Input/Assistant/ToolCallPart/ToolResultPart 混合，含一段大文本。

    工具名用 read：S4（文件清单折叠，零模型）会先于 S3 执行并挡住内部会话路径，
    为了冒烟必须打内部会话，这里故意只用 ToolCallPart 造往返而不留 read 名
    （工具名用 grep），让 S4 返回 None、阶梯落到 S3。
    """
    big = "配置快照: " + ("kymido-harness 参数 v=1; " * 900)  # 每条 ~25KB，撑大窗口占比
    for turn in range(1, 13):
        agent.append(turn, Input(f"[turn {turn}] 请检查模块 {turn} 的状态并修一个解析 bug"))
        if turn == 3:
            agent.append(turn, Input(big))
        agent.append(turn, Assistant(f"[turn {turn}] 先读配置，再定位 parser 的边界条件。"))
        if turn % 3 == 0:
            agent.append(turn, ToolCallPart(Call(id=f"tc{turn}", name="grep", arguments=json.dumps({"pattern": f"parse_{turn}"}))))
            agent.append(turn, ToolResultPart(Result(call_id=f"tc{turn}", output=f"def parse_{turn}(): ... ({'x' * 400})")))
        agent.append(turn, TurnEnd(Completed()))


def _observe(event) -> None:  # noqa: ANN001 - 观察者回调
    kind = event[0]
    if kind == "call":
        print(f"  [tool call] {event[1].name} {event[1].arguments[:80]}")
    else:
        print(f"  [tool result] failed={event[1].failed} {event[1].output[:80]}")


def main() -> int:
    base_url = os.environ.get("SMOKE_BASE_URL", "")
    api_key = os.environ.get("SMOKE_API_KEY", "")
    model_name = os.environ.get("SMOKE_MODEL", "")
    missing = [name for name, value in (("SMOKE_BASE_URL", base_url), ("SMOKE_API_KEY", api_key), ("SMOKE_MODEL", model_name)) if not value]
    if missing:
        print(f"SKIP: 缺少环境变量 {', '.join(missing)} —— 设置 SMOKE_BASE_URL / SMOKE_API_KEY / SMOKE_MODEL 后重跑")
        return 0

    from g1_model_request import factory
    from g1_model_request.openai_model import OpenAiConfig, OpenAiModel

    backend = _MinimalBackend(base_url, api_key)
    # 冒烟直接用 OpenAiModel（单请求接口），绕过 ModelFactory 的会话层。

    class _SingleModel:
        """Model 协议：OpenAiModel 的一层薄壳（模型名固定为 SMOKE_MODEL）。"""

        name = f"smoke:{model_name}"

        def request(self, value: Request) -> Response:
            config = RequestConfig(model=model_name, output_max=4096)
            return OpenAiModel(OpenAiConfig(model=model_name, backend=backend), config).request(value)

    model = _SingleModel()

    tmp = Path(tempfile.mkdtemp(prefix="kymido-smoke-"))
    storage = Storage.open(str(tmp / "sessions.db"))
    try:
        agent = Agent(1)
        agent.storage = storage
        agent.compaction_session_enabled = True
        # 窗口压小，让占比超过 S3 阈值（0.90）；保留尾部 2 个 turn。
        # 历史可见 token 约 7k，窗口取 7000 时占比 >0.9 触发 S3/S5。
        agent.context_options = Options(window_tokens=7_000, keep_tail_turns=2, max_session_rounds=12)
        _synthetic_history(agent)
        storage.append_turn(1, list(agent.records))
        persisted = len(agent.records)  # 已落库的前缀长度（goal 调用后前移）

        # goal 声明：主线 + 一个被取消的焦点（验证 cancelled 段进入压缩 prompt）。
        # 与运行时同路径：经 tool_dispatch.dispatch 执行，ToolCallPart/ToolResultPart
        # 落进 agent.records（随 storage.append_turn 落库可查），不是直接 invoke。
        from g1_harness_tools.goal import GOAL_NAME, GoalTool
        from g2_harness_runtime.tool_dispatch import dispatch

        goal = GoalTool(storage, 1, prompts=prompt_registry)
        env = Env(cwd=".")
        print("== goal 声明（经 dispatch，记录进会话库）==")

        def goal_dispatch(cid: str, arguments: str) -> Result:
            call = Call(id=cid, name=GOAL_NAME, arguments=arguments)
            agent.append(agent.next_turn_id, ToolCallPart(call))
            result = dispatch(call, (goal,),
                              CallContext(session_id=1, turn_id=agent.next_turn_id, round=0, internal=False, call_index=0),
                              env)
            agent.append(agent.next_turn_id, ToolResultPart(result))
            print(f"  [{result.output.splitlines()[0][:60]}] failed={result.failed}")
            return result

        goal_dispatch("g1", '{"action": "create", "type": "target", "title": "修复 parser 模块"}')
        goal_dispatch("g2", '{"action": "create", "type": "focus", "title": "重构配置读取"}')
        goal_dispatch("g3", '{"action": "finish", "type": "focus", "status": "cancelled", "reason": "方向不对，先修 bug"}')
        # goal 调用的 ToolCall/Result 记录落库（entries 表可查）。
        storage.append_turn(1, list(agent.records)[persisted:])
        persisted = len(agent.records)

        before_tokens = estimate_visible_tokens(agent.records)
        print(f"== 压缩前：可见 token 估算 {before_tokens} / 窗口 7000（占比 {before_tokens / 7000:.2f}）==")
        print("== 记录数 ==")
        print(f"  {len(agent.records)} records, seq 1..{agent.next_id - 1}")

        print("== compact_if_needed（S3 内部会话路径）==")
        calls_seen: list[str] = []
        original_append = agent.append

        def append_and_track(turn_id: int, part) -> None:  # noqa: ANN001
            original_append(turn_id, part)

        agent.append = append_and_track  # type: ignore[method-assign]

        # 内部会话的 context 工具调用序列：从 Storage/records 里拿不到，挂观察者走 runner。
        # 简化：包一层 compaction_session.run 记录 tool_calls。
        from g2_harness_runtime import compaction_session as cs

        original_run = cs.run

        def tracking_run(model_arg, history, from_index, to_index, until, instruction, control, max_rounds=12, declared=(), transcript_out=None):  # noqa: ANN001
            rounds = {"n": 0}

            class _TrackingModel:
                name = getattr(model_arg, "name", "model")

                def request(self, value: Request) -> Response:
                    rounds["n"] += 1
                    response = model_arg.request(value)
                    for record in value.history:
                        pass
                    for call in response.tool_calls or ():
                        if call.name == "context":
                            try:
                                action = json.loads(call.arguments).get("action", "?")
                            except ValueError:
                                action = "?"
                            calls_seen.append(action)
                    return response

            outcome = original_run(_TrackingModel(), history, from_index, to_index, until, instruction, control, max_rounds=max_rounds, declared=declared, transcript_out=transcript_out)
            print(f"  [内部会话] 轮数 {rounds['n']}, context 动作序列 {calls_seen}")
            return outcome

        cs.run = tracking_run  # type: ignore[assignment]

        from g1_harness_context.compaction import _STAGE_HANDLERS, Stage

        original_rewrite = _STAGE_HANDLERS[Stage.AUTO_COMPACT]
        original_summarize = _STAGE_HANDLERS[Stage.MICROCOMPACT]

        def hook_summarize(model_arg, history, options, control, session_runner=None, prompts=None):
            print("  [stage] S3 microcompact -> 内部会话")
            return original_summarize(model_arg, history, options, control, session_runner, prompts)

        def hook_rewrite(model_arg, history, options, control, session_runner=None, prompts=None):
            print("  [stage] S5 auto compact -> 内部会话")
            return original_rewrite(model_arg, history, options, control, session_runner, prompts)

        _STAGE_HANDLERS[Stage.MICROCOMPACT] = hook_summarize
        _STAGE_HANDLERS[Stage.AUTO_COMPACT] = hook_rewrite

        try:
            # 占比打到 S3 阈值之上：incoming 给 0，让历史本身撑满。
            compacted = compact_if_needed(
                model,
                agent.records,
                turn_id=agent.next_turn_id,
                incoming_tokens=0,
                options=agent.context_options,
                control=Control(),
                append=agent.append,
                session_runner=agent._compaction_session_runner(),
                prompts=prompt_registry,
            )
        finally:
            cs.run = original_run  # type: ignore[assignment]
            _STAGE_HANDLERS[Stage.MICROCOMPACT] = original_summarize
            _STAGE_HANDLERS[Stage.AUTO_COMPACT] = original_rewrite

        print(f"== compact_if_needed 返回 {compacted} ==")
        summary = last_summary(agent.records)
        if summary is None:
            print("!! 没有写入检查点（模型未完成 commit 握手）——查看上方失败原因")
            return 1
        print(f"== Summary 检查点 until={summary.until} ==")
        print("  " + summary.text[:400].replace("\n", "\n  "))

        print("== 压缩后 token 估算 ==")
        after_tokens = estimate_visible_tokens(agent.records)
        print(f"  可见 token {after_tokens}（压缩前 {before_tokens}）")

        # 压缩后新增 records（检查点记录）落库：从 DB 读回才能证明真正持久化。
        # （goal 调用的记录已在压缩前落库，这里只补其后的新增记录。）
        storage.append_turn(1, list(agent.records)[persisted:])

        print("== context_sections 表行（从 SQLite 读回）==")
        section_rows = storage.load_context_sections(1)
        assert section_rows, "context_sections 未落库"
        for row in section_rows:
            print(f"  until={row.until_id} {row.section:18} refs={row.refs[:60]} | {row.text[:70].replace(chr(10), ' / ')}")

        print("== segments 表行（goal/focus 声明日志）==")
        for row in storage.load_segments(1):
            print(f"  seg={row.segment_id} ord={row.ordinal} {row.item_type:6} until={row.until_id} | {row.text[:70]}")

        declared = _load_declared_segments(storage, 1, 1, agent.next_id - 1)
        print(f"== 声明投影（_load_declared_segments）== {len(declared)} 段")
        for d in declared:
            print(f"  focus#{d.focus_id} [{d.from_seq}, {d.to_seq}) {d.note[:70]}")

        print("== session_history overview（最新摘要原文的大纲）==")
        history_tool = SessionHistoryTool(lambda: list(agent.records), prompts=prompt_registry)
        overview = history_tool.invoke(Call(id="sh1", name="session_history", arguments='{"action": "summary"}'), env)
        print(overview.output)
        assert not overview.failed, "session_history overview 失败"
        listed = history_tool.invoke(Call(id="sh2", name="session_history", arguments='{"action": "list", "limit": 5}'), env)
        print("== session_history list（limit=5）==")
        print(listed.output)
        assert any(d.focus_id is not None and "[cancelled]" in d.note for d in declared), "cancelled 段未进入声明投影"
        assert any(action in ("section", "drop", "commit") for action in calls_seen), "context 工具调用序列为空"

        # 落库留痕证明：会话库里的 records（goal 调用）与 internal_transcripts
        # （内部会话转录，无论 commit 成败都落库，含失败动作）都能查回。
        print("== records 中的 goal 调用记录（会话库 entries 表）==")
        for record in storage.load_history(1):
            match record.part:
                case ToolCallPart(c) if c.name == GOAL_NAME:
                    print(f"  [seq={record.id}] tool_call goal {c.arguments[:60]}")
                case ToolResultPart(res) if res.call_id in {"g1", "g2", "g3"}:
                    print(f"  [seq={record.id}] tool_result failed={res.failed} {res.output[:60]}")

        print("== internal_transcripts 落库证明（内部会话转录，含失败动作）==")
        transcripts = storage.load_internal_transcripts(1)
        assert transcripts, "internal_transcripts 未落库"
        from g1_harness_storage.codec import decode_part

        for row in transcripts:
            parts = [decode_part(item["kind"], item["payload"], item["tool_call_id"]) for item in json.loads(row.records)]
            kinds: dict[str, int] = {}
            failed_calls: list[str] = []
            for part in parts:
                name = type(part).__name__
                kinds[name] = kinds.get(name, 0) + 1
                if isinstance(part, ToolResultPart) and part.result.failed:
                    failed_calls.append(part.result.output[:50])
            print(f"  transcript {row.transcript_id} created_at={row.created_at}: {len(parts)} 条 {kinds}")
            for output in failed_calls:
                print(f"    失败动作留痕: {output}")
        assert len(transcripts) >= 1, "内部会话转录没有落库"

        # 通过标准（从 DB 读回，不是内存断言）：定稿是干净纯文本上下文——
        # 有 Objective 段落，无 markdown 标题（##）、无引用标记、无索引块。
        db_summary = [record for record in storage.load_history(1) if isinstance(record.part, Summary)]
        assert db_summary, "entries 表里没有 kind=summary 的记录"
        text = db_summary[-1].part.text
        print("== entries 表读回的 kind=summary 定稿（全文）==")
        print(text)
        assert text.startswith("Objective\n"), "DB 读回的定稿缺 Objective 段落"
        assert "##" not in text, "定稿混入了 markdown 标题"
        assert "[seq=" not in text and "[focus=" not in text, "定稿混入了引用标记"
        assert "Focus Index" not in text and "__" not in text, "定稿混入了索引块"
        print("== 冒烟通过：压缩会话链路（真模型）端到端 OK；DB 读回定稿为干净纯文本上下文 ==")
        return 0
    finally:
        storage.close()


if __name__ == "__main__":
    raise SystemExit(main())
