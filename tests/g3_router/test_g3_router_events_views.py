"""g3_router：事件编码、历史/会话视图投影、访问控制与流式 prompt 端到端。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from aiohttp.test_utils import TestClient, TestServer

from g0_core.harness_types.model_contract import Request, RequestConfig, Response
from g0_core.harness_types.record import (
    Assistant,
    Cancelled,
    Completed,
    Failed,
    Final,
    FinalMissing,
    Input,
    MaxIters,
    Reasoning,
    Record,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Call, Result
from g0_core.http.application import create_app
from g1_harness_storage import Storage
from g2_harness_runtime import RuntimeConfig
from g3_router.harness_routes import HARNESS_RUNTIME_KEY
from g3_router import (
    HARNESS_ROUTES,
    Forbidden,
    RouterRuntime,
    StreamBusy,
    UnknownSession,
    event,
    failure_view,
    git_root,
    parse_session_id,
    require_runtime,
    views,
)


# ---- event ----


def test_tool_kind_and_preview_mapping() -> None:
    """工具类别是展示映射，真实名字保持独立；preview_arg 截断到 120 字符。"""
    assert event.tool_kind("goal", '{"action":"done"}') == "completion"
    assert event.tool_kind("goal", '{"action":"show"}') == "other"
    assert event.tool_kind("read") == "read"
    assert event.tool_kind("grep") == "search"
    assert event.tool_kind("write") == "edit"
    assert event.tool_kind("bash") == "execute"
    assert event.tool_kind("frobnicate") == "other"
    assert event.preview_arg("x" * 500) == "x" * 120


def test_stop_wire_distinguishes_reasons() -> None:
    """stop_wire 区分 final_missing 与 failed；stop_error 只对 failed 返回文案。"""
    assert event.stop_wire(FinalMissing()) == "final_missing"
    assert event.stop_wire(Failed("boom")) == "failed"
    assert event.stop_wire(Completed()) == "end_turn"
    assert event.stop_wire(Cancelled()) == "cancelled"
    assert event.stop_wire(MaxIters()) == "max_turn_requests"
    assert event.stop_error(Failed("boom")) == "boom"
    assert event.stop_error(Completed()) is None


def test_encode_event_is_single_ndjson_line() -> None:
    """事件帧编码为单行 NDJSON，携带尝试 id 与真实工具名。"""
    line = event.encode_event(event.tool_start("call-1", "goal", '{"action":"done"}'))
    assert line.endswith(b"\n") and line.count(b"\n") == 1
    payload = json.loads(line)
    assert payload["type"] == "tool_start" and payload["name"] == "goal" and payload["kind"] == "completion"
    final_line = event.text_event("final", "report", 2)
    assert json.loads(event.encode_event(final_line)) == {"type": "final", "text": "report", "attempt_id": 2}
    assert json.loads(event.encode_event(event.done_event("final_missing"))) == {"type": "done", "stop_reason": "final_missing"}
    assert json.loads(event.encode_event(event.response_reset(3))) == {"type": "response_reset", "attempt_id": 3}


# ---- views ----


def test_git_root_walks_up_and_resolves_worktree(tmp_path: Path) -> None:
    """git_root 向上找到仓库根；worktree 的 .git 文件按 gitdir 归到主仓库；没有 .git 返回 None。"""
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    inside = tmp_path / "repo" / "sub" / "dir"
    inside.mkdir(parents=True)
    plain = tmp_path / "plain" / "dir"
    plain.mkdir(parents=True)
    assert git_root(str(inside)) == str(tmp_path / "repo")
    assert git_root(str(plain)) is None or git_root(str(plain)) == git_root(str(tmp_path))  # 临时目录可能位于仓库内

    (tmp_path / "main" / ".git" / "worktrees" / "wt").mkdir(parents=True)
    (tmp_path / "wt" / "sub").mkdir(parents=True)
    (tmp_path / "wt" / ".git").write_text(f"gitdir: {tmp_path}/main/.git/worktrees/wt\n", encoding="utf-8")
    assert git_root(str(tmp_path / "wt" / "sub")) == str(tmp_path / "main")


def test_history_projection_kinds_and_turn_end(tmp_path: Path) -> None:
    """history 投影：summary 跳过；tool_call 带 kind/title/input；turn_end 带 stopReason/error/elapsedMs。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, str(tmp_path))
        records = [
            Record(1, None, 1, Input("hi"), created_at=1000),
            Record(2, 1, 1, Reasoning("think"), created_at=1010),
            Record(3, 2, 1, ToolCallPart(Call("c1", "read", '{"path":"a"}')), created_at=1020),
            Record(4, 3, 1, ToolResultPart(Result("c1", "content", False)), created_at=1030),
            Record(5, 4, 1, Final("report"), created_at=1040),
            Record(6, 5, 1, Summary(5, "checkpoint"), created_at=1050),
            Record(7, 6, 1, TurnEnd(Completed()), created_at=1100),
        ]
        storage.append_turn(1, records)
        del storage  # closed in finally

        runtime = RouterRuntime(RuntimeConfig(database_path=str(tmp_path / "sessions.db"), cwd=str(tmp_path)))
        try:
            messages = views.history(runtime.host, 1)
            kinds = [m["kind"] for m in messages]
            assert kinds == ["input", "reasoning", "tool_call", "tool_result", "final", "turn_end"]
            call = messages[2]
            assert call["toolName"] == "read" and call["toolKind"] == "read"
            assert call["toolTitle"] == 'read {"path":"a"}' and call["toolInput"] == "path: a"
            assert call["toolInputLines"] == 1 and call["toolInputChars"] == len("path: a")
            reasoning = messages[1]
            assert reasoning["text"] == "think" and reasoning["preview"] is False
            assert reasoning["textChars"] == 5 and reasoning["textLines"] == 1
            result = messages[3]
            assert result["toolOutput"] == "content" and result["toolFailed"] is False
            assert result["toolOutputLines"] == 1 and result["toolOutputChars"] == 7
            end = messages[5]
            assert end["stopReason"] == "end_turn" and end["error"] is None and end["elapsedMs"] == 100

            rows = views.sessions(runtime.host)
            assert len(rows) == 1
            row = rows[0]
            assert row["sessionId"] == "1" and row["cwd"] == str(tmp_path)
            assert row["status"] == "completed" and row["lastStop"] == "completed"
            assert row["repoRoot"] == git_root(str(tmp_path))
        finally:
            runtime.close()
    finally:
        try:
            storage.close()
        except Exception:
            pass


def test_entry_detail_pairs_tool_result_within_same_turn_after_target(tmp_path: Path) -> None:
    """call id 不全会话唯一：配对只认同一 turn 内目标之后的第一条 tool_result。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, str(tmp_path))
        records = [
            # turn 1：call_0 → OLD
            Record(1, None, 1, Input("hi")),
            Record(2, 1, 1, ToolCallPart(Call("call_0", "read", '{"path":"old"}'))),
            Record(3, 2, 1, ToolResultPart(Result("call_0", "OLD", False))),
            Record(4, 3, 1, TurnEnd(Completed())),
            # turn 2：同一 call_0 → NEW，不能拿到 turn 1 的 OLD
            Record(5, 4, 2, Input("again")),
            Record(6, 5, 2, ToolCallPart(Call("call_0", "read", '{"path":"new"}'))),
            Record(7, 6, 2, ToolResultPart(Result("call_0", "NEW", False))),
            Record(8, 7, 2, TurnEnd(Completed())),
            # turn 3：批次被拒（同一 call 先落 reminder 再重试），重试后的 call_0 拿真实输出
            Record(9, 8, 3, Input("retry")),
            Record(10, 9, 3, ToolCallPart(Call("call_0", "bash", '{"command":"ls"}'))),
            Record(11, 10, 3, ToolResultPart(Result("call_0", "REMINDER", True))),
            Record(12, 11, 3, ToolCallPart(Call("call_0", "bash", '{"command":"ls"}'))),
            Record(13, 12, 3, ToolResultPart(Result("call_0", "REAL", False))),
            Record(14, 13, 3, TurnEnd(Completed())),
            # turn 4：没有配对结果；不能漏进 turn 5 的同名 call_0
            Record(15, 14, 4, Input("no result")),
            Record(16, 15, 4, ToolCallPart(Call("call_0", "read", '{"path":"dangling"}'))),
            Record(17, 16, 4, TurnEnd(Completed())),
            # turn 5：同 call_0 的结果
            Record(18, 17, 5, Input("next")),
            Record(19, 18, 5, ToolCallPart(Call("call_0", "read", '{"path":"next"}'))),
            Record(20, 19, 5, ToolResultPart(Result("call_0", "NEXT", False))),
            Record(21, 20, 5, TurnEnd(Completed())),
        ]
        storage.append_turn(1, records)
    finally:
        storage.close()

    runtime = RouterRuntime(RuntimeConfig(database_path=str(tmp_path / "sessions.db"), cwd=str(tmp_path)))
    try:
        host = runtime.host
        assert views.entry_detail(host, 1, 6)["toolOutput"] == "NEW"
        assert views.entry_detail(host, 1, 10)["toolOutput"] == "REMINDER"
        assert views.entry_detail(host, 1, 12)["toolOutput"] == "REAL"
        dangling = views.entry_detail(host, 1, 16)
        assert dangling["toolInput"] == "path: dangling"
        assert "toolOutput" not in dangling
        assert views.entry_detail(host, 1, 19)["toolOutput"] == "NEXT"
    finally:
        runtime.close()


def test_session_status_reflects_running_and_archived(tmp_path: Path) -> None:
    """会话行 status：archived 优先，其次 running，最后 last_stop 或 idle。"""
    runtime = RouterRuntime(RuntimeConfig(database_path=str(tmp_path / "sessions.db"), cwd=str(tmp_path)))
    try:
        sid = runtime.host.create_session()
        row = views.sessions(runtime.host)[0]
        assert row["status"] == "idle" and row["pinned"] is False and row["workspaceId"] is not None
        runtime.host.set_pinned(sid, True)
        runtime.host.set_archived(sid, True)
        row = views.sessions(runtime.host)[0]
        assert row["status"] == "archived" and row["archived"] and row["pinned"]
    finally:
        runtime.close()


# ---- access ----


def test_parse_session_id_requires_positive_integer() -> None:
    """会话 id 必须是正整数文本。"""
    assert parse_session_id("42") == 42
    for bad in ("0", "-1", "abc", ""):
        with pytest.raises(UnknownSession):
            parse_session_id(bad)


def test_require_runtime_owner_rules() -> None:
    """owner_key 为空要求管理员角色；否则要求 user_key 等于 owner_key。"""
    runtime = RouterRuntime(RuntimeConfig(database_path=":memory:", cwd="/tmp"))
    try:
        owner_scoped = RouterRuntime(RuntimeConfig(database_path=":memory:", cwd="/tmp"), owner_key="alice")
        assert require_runtime(runtime, "anyone", 10) is runtime
        with pytest.raises(Forbidden):
            require_runtime(runtime, "anyone", 1)
        with pytest.raises(Exception):
            require_runtime(None, "anyone", 100)
        assert require_runtime(owner_scoped, "alice", 1) is owner_scoped
        with pytest.raises(Forbidden):
            require_runtime(owner_scoped, "bob", 100)
    finally:
        runtime.close()
        try:
            owner_scoped.close()  # type: ignore[possibly-undefined]
        except Exception:
            pass


def test_failure_view_maps_internal_errors() -> None:
    """failure_view 把内部错误映射到固定 (status, code) 表。"""
    assert failure_view(Forbidden()).status == 403
    assert failure_view(StreamBusy()).code == "harness_busy"
    assert failure_view(UnknownSession("x")).status == 404
    assert failure_view(Exception("other")).code == "harness_protocol_error"


# ---- HTTP 端到端 ----


class _FakeSession:
    def __init__(self, model: "_FakeModel") -> None:
        self._model = model
        self.closed = False

    @property
    def model(self) -> "_FakeModel":
        return self._model

    def cancel(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class _FakeModel:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.index = 0

    def request(self, value: Request) -> Response:
        from g0_core.harness_types.model_contract import ModelCallError

        if self.index >= len(self.responses):
            raise ModelCallError("Failed")
        step = self.responses[self.index]
        self.index += 1
        if isinstance(step, ModelCallError):
            raise step
        if value.sink is not None and step.text:
            value.sink(("text", step.text))
        return step


class _Factory:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = responses

    def create(self, config: RequestConfig) -> _FakeSession:
        return _FakeSession(_FakeModel(self.responses))


class _LocalAuth:
    def verify_access(self, token: str, jwt_secret: str) -> Any:
        return type("C", (), {"sub": "local", "role": 100})()

    def claim_sub(self, claims: Any) -> str:
        sub: str = claims.sub
        return sub

    def claim_role(self, claims: Any) -> int:
        role: int = claims.role
        return role


def _app(tmp_path: Path, responses: list[Any]) -> tuple[Any, RouterRuntime]:
    runtime = RouterRuntime(
        RuntimeConfig(
            database_path=str(tmp_path / "sessions.db"),
            cwd=str(tmp_path),
            home_dir=str(tmp_path),
            model_factory=_Factory(responses),
        )
    )
    app = create_app(HARNESS_ROUTES, auth_policy=_LocalAuth(), jwt_secret="x")
    app[HARNESS_RUNTIME_KEY] = runtime
    return app, runtime


def run_async(coro: Any) -> Any:
    """在测试里同步执行一个协程。"""
    return asyncio.run(coro)


def test_http_history_preview_and_entry_detail(tmp_path: Path) -> None:
    """history 只带简略预览（文本首行、工具前 7 行）与统计；session/entry 按 seq 返回全文。"""
    output = "\n".join(f"line {i}" for i in range(30))
    arguments = json.dumps({"command": "echo hi", "content": "\n".join(f"row {i}" for i in range(12))})
    reasoning_text = "先看目录结构\n" + "\n".join(f"思考第 {i} 行" for i in range(20))
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, str(tmp_path))
        records = [
            Record(1, None, 1, Input("hi"), created_at=1000),
            Record(2, 1, 1, Reasoning(reasoning_text), created_at=1010),
            Record(3, 2, 1, ToolCallPart(Call("c1", "bash", arguments)), created_at=1020),
            Record(4, 3, 1, ToolResultPart(Result("c1", output, False)), created_at=1030),
            Record(5, 4, 1, TurnEnd(Completed()), created_at=1040),
        ]
        storage.append_turn(1, records)
    finally:
        storage.close()

    app, runtime = _app(tmp_path, [])
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.post("/api/harness/session/history", json={"session_id": "1"}, headers=h)
                messages = (await r.json())["messages"]
                reasoning = messages[1]
                assert reasoning["text"] == "先看目录结构" and reasoning["preview"] is True
                assert reasoning["textLines"] == 21 and reasoning["textChars"] == len(reasoning_text)
                assert reasoning["textTokens"] > 0
                call = messages[2]
                call_lines = call["toolInput"].splitlines()
                assert call["toolInputLines"] == 13 and len(call_lines) == 7
                assert call_lines[0] == "command: echo hi" and call_lines[1] == "content: row 0"
                assert call["toolInputChars"] == len("\n".join(["command: echo hi", "content: " + "\n".join(f"row {i}" for i in range(12))]))
                result = messages[3]
                assert result["toolOutputLines"] == 30 and len(result["toolOutput"].splitlines()) == 7
                assert result["toolOutput"].splitlines()[0] == "line 0"
                assert result["toolOutputChars"] == len(output)

                # 思考条目按 seq 取全文。
                r = await client.post("/api/harness/session/entry", json={"session_id": "1", "seq": 2}, headers=h)
                assert r.status == 200
                detail = await r.json()
                assert detail["kind"] == "reasoning" and detail["text"] == reasoning_text

                # 工具条目按 tool_call 的 seq 取全文（输入 + 配对输出）。
                r = await client.post("/api/harness/session/entry", json={"session_id": "1", "seq": 3}, headers=h)
                assert r.status == 200
                detail = await r.json()
                assert detail["kind"] == "tool_call"
                assert len(detail["toolInput"].splitlines()) == 13
                assert detail["toolInput"].splitlines()[0] == "command: echo hi"
                assert detail["toolOutput"] == output

                r = await client.post("/api/harness/session/entry", json={"session_id": "1", "seq": 999}, headers=h)
                assert r.status == 404
                r = await client.post("/api/harness/session/entry", json={"session_id": "1"}, headers=h)
                assert r.status == 400

        run_async(scenario())
    finally:
        runtime.close()


def test_history_keeps_assistant_text_full(tmp_path: Path) -> None:
    """assistant 正文不截断（无 final 的消息靠它展示与复制）；只有 reasoning 带预览字段。"""
    body = "第一行\n第二行……" + "很长" * 150
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, str(tmp_path))
        records = [
            Record(1, None, 1, Input("hi"), created_at=1000),
            Record(2, 1, 1, Assistant(body), created_at=1010),
            Record(3, 2, 1, Reasoning(body), created_at=1020),
            Record(4, 3, 1, TurnEnd(Cancelled()), created_at=1030),
        ]
        storage.append_turn(1, records)
    finally:
        storage.close()
    runtime = RouterRuntime(RuntimeConfig(database_path=str(tmp_path / "sessions.db"), cwd=str(tmp_path)))
    try:
        messages = views.history(runtime.host, 1)
        assistant = messages[1]
        assert assistant["kind"] == "assistant" and assistant["text"] == body
        assert "preview" not in assistant and "textChars" not in assistant
        assert len(assistant["text"]) > views.TEXT_PREVIEW_CHARS
        detail = views.entry_detail(runtime.host, 1, 2)
        assert detail["kind"] == "assistant" and detail["text"] == body
        reasoning = messages[2]
        assert reasoning["text"] == "第一行" and reasoning["preview"] is True
    finally:
        runtime.close()


def test_entry_detail_scopes_tool_output_to_same_turn(tmp_path: Path) -> None:
    """call id 可跨回合重复：entry_detail 只向后、同 turn 内配对，不拿别的回合的输出。"""
    storage = Storage.open(str(tmp_path / "sessions.db"))
    try:
        storage.save_cwd(1, str(tmp_path))
        records = [
            Record(1, None, 1, Input("one"), created_at=1000),
            Record(2, 1, 1, ToolCallPart(Call("call_0", "bash", '{"command":"first"}')), created_at=1010),
            Record(3, 2, 1, ToolResultPart(Result("call_0", "FIRST OUT", False)), created_at=1020),
            Record(4, 3, 1, TurnEnd(Completed()), created_at=1030),
            Record(5, 4, 2, Input("two"), created_at=2000),
            Record(6, 5, 2, ToolCallPart(Call("call_0", "bash", '{"command":"second"}')), created_at=2010),
            Record(7, 6, 2, ToolResultPart(Result("call_0", "SECOND OUT", False)), created_at=2020),
            Record(8, 7, 2, TurnEnd(Completed()), created_at=2030),
            Record(9, 8, 3, Input("three"), created_at=3000),
            Record(10, 9, 3, ToolCallPart(Call("call_0", "bash", '{"command":"third"}')), created_at=3010),
            Record(11, 10, 3, TurnEnd(Cancelled()), created_at=3020),
        ]
        storage.append_turn(1, records)
    finally:
        storage.close()
    runtime = RouterRuntime(RuntimeConfig(database_path=str(tmp_path / "sessions.db"), cwd=str(tmp_path)))
    try:
        second = views.entry_detail(runtime.host, 1, 6)
        assert second is not None and second["toolOutput"] == "SECOND OUT"
        assert second["toolInput"] == "command: second"
        third = views.entry_detail(runtime.host, 1, 10)
        assert third is not None and "toolOutput" not in third
        assert views.entry_detail(runtime.host, 1, 999) is None
    finally:
        runtime.close()


def test_token_estimate_and_tool_input_match_frontend_samples() -> None:
    """与前端共用 parity_samples.json：token 估算与工具参数格式化的输出必须一致。"""
    fixture = Path(__file__).resolve().parents[2] / "ui" / "kit" / "chat-message" / "parity_samples.json"
    samples = json.loads(fixture.read_text(encoding="utf-8"))
    for sample in samples["token_samples"]:
        assert views._estimate_tokens(sample["text"]) == sample["tokens"], sample["text"]
    for sample in samples["tool_input_samples"]:
        assert views._tool_input_text(sample["arguments"]) == sample["text"], sample["arguments"]


def test_http_session_crud_and_errors(tmp_path: Path) -> None:
    """HTTP 会话接口：建会话、列表、改名、归档、置顶、历史、删除与错误码。"""
    app, runtime = _app(tmp_path, [])
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/api/harness/status", headers=h)
                assert r.status == 200 and (await r.json())["session_id"] is None

                r = await client.post("/api/harness/session", json={"title": "t1"}, headers=h)
                assert r.status == 200
                body = await r.json()
                sid = body["session_id"]
                assert sid == "1" and body["cwd"] == str(tmp_path)

                r = await client.get("/api/harness/sessions", headers=h)
                sessions = (await r.json())["sessions"]
                assert len(sessions) == 1 and sessions[0]["sessionId"] == "1" and sessions[0]["title"] == "t1"

                r = await client.post("/api/harness/session/rename", json={"session_id": sid, "title": "renamed"}, headers=h)
                assert r.status == 200 and (await r.json()) == {}
                r = await client.post("/api/harness/session/pin", json={"session_id": sid}, headers=h)
                assert r.status == 200
                r = await client.post("/api/harness/session/archive", json={"session_id": sid}, headers=h)
                assert r.status == 200
                r = await client.get("/api/harness/sessions", headers=h)
                assert (await r.json())["sessions"][0]["status"] == "archived"
                r = await client.post("/api/harness/session/unarchive", json={"session_id": sid}, headers=h)
                assert r.status == 200
                r = await client.post("/api/harness/session/read", json={"session_id": sid}, headers=h)
                assert r.status == 200
                r = await client.post("/api/harness/session/history", json={"session_id": sid}, headers=h)
                assert r.status == 200 and (await r.json())["messages"] == []
                r = await client.post("/api/harness/session/unpin", json={"session_id": sid}, headers=h)
                assert r.status == 200

                # 未知会话 → 404；非法 JSON → 400；缺认证 → 401
                r = await client.post("/api/harness/session/history", json={"session_id": "999"}, headers=h)
                assert r.status == 404 and (await r.json())["code"] == "harness_unknown_session"
                r = await client.post("/api/harness/session/rename", data=b"{bad", headers=h)
                assert r.status == 400 and (await r.json())["code"] == "bad_request"
                r = await client.get("/api/harness/status")
                assert r.status == 401

                r = await client.post("/api/harness/session/archive", json={"session_id": sid}, headers=h)
                r = await client.post("/api/harness/session/delete", json={"session_id": sid}, headers=h)
                assert r.status == 200

        run_async(scenario())
    finally:
        runtime.close()


def test_http_prompt_streams_ndjson_events(tmp_path: Path) -> None:
    """prompt 返回 application/x-ndjson：response_start → tool_start/end → final → done。"""
    responses = [
        Response("report", tool_calls=(Call("c1", "goal", '{"action":"done"}'),)),
    ]
    app, runtime = _app(tmp_path, responses)
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.post("/api/harness/session", json={}, headers=h)
                sid = (await r.json())["session_id"]
                r = await client.post(
                    "/api/harness/prompt",
                    json={"session_id": sid, "text": "hi", "model": "m1", "thinking": "high", "context_window": 4096},
                    headers=h,
                )
                assert r.status == 200
                assert r.headers["Content-Type"].startswith("application/x-ndjson")
                lines = [json.loads(line) for line in (await r.text()).splitlines() if line]
                types = [line["type"] for line in lines]
                assert "response_start" in types and "final" in types and types[-1] == "done"
                assert lines[-1]["stop_reason"] == "end_turn"
                final = next(line for line in lines if line["type"] == "final")
                assert final["text"] == "report" and final["attempt_id"] == 1
                tool_start = next(line for line in lines if line["type"] == "tool_start")
                assert tool_start["name"] == "goal" and tool_start["kind"] == "completion"
                tool_end = next(line for line in lines if line["type"] == "tool_end")
                assert tool_end["status"] == "completed"

                r = await client.post("/api/harness/session/history", json={"session_id": sid}, headers=h)
                kinds = [m["kind"] for m in (await r.json())["messages"]]
                assert kinds == ["input", "tool_call", "tool_result", "final", "turn_end"]

        run_async(scenario())
    finally:
        runtime.close()


def test_http_prompt_failure_emits_error_and_done_failed(tmp_path: Path) -> None:
    """模型失败时流里出现 error + done(failed)，同时返回 200 的 NDJSON。"""
    from g0_core.harness_types.model_contract import ModelCallError

    app, runtime = _app(tmp_path, [ModelCallError("Failed")])
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.post("/api/harness/session", json={}, headers=h)
                sid = (await r.json())["session_id"]
                r = await client.post("/api/harness/prompt", json={"session_id": sid, "text": "hi", "model": "m"}, headers=h)
                lines = [json.loads(line) for line in (await r.text()).splitlines() if line]
                assert lines[-1] == {"type": "done", "stop_reason": "failed"}
                assert any(line["type"] == "error" and line["message"] == "Failed" for line in lines)

        run_async(scenario())
    finally:
        runtime.close()


def test_http_workspaces_and_directories(tmp_path: Path) -> None:
    """workspaces / dirs 接口返回前端契约形状（workspaces / home / dirs[].hasChildren）。"""
    home = tmp_path / "home"
    (home / "alpha").mkdir(parents=True)
    (home / ".hidden").mkdir()
    app, runtime = _app(tmp_path, [])
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/api/harness/workspaces", headers=h)
                assert r.status == 200 and (await r.json()) == {"workspaces": []}
                r = await client.post("/api/harness/workspaces", json={"path": str(home), "title": "Home"}, headers=h)
                assert r.status == 200
                created = await r.json()
                assert created["path"] == str(home) and created["title"] == "Home"
                r = await client.post("/api/harness/workspaces", json={"path": "relative"}, headers=h)
                assert r.status == 400
                r = await client.post("/api/harness/dirs", json={}, headers=h)
                assert r.status == 200
                listing = await r.json()
                assert listing["home"] == str(tmp_path) and "dirs" in listing
                r = await client.post("/api/harness/dirs", json={"path": str(home)}, headers=h)
                listing = await r.json()
                assert listing["path"] == str(home)
                assert listing["dirs"] == [{"name": "alpha", "path": str(home / "alpha"), "hasChildren": False}]
                r = await client.post("/api/harness/dirs", json={"path": "/etc"}, headers=h)
                assert r.status == 400

        run_async(scenario())
    finally:
        runtime.close()


def test_http_recent_dirs_endpoints(tmp_path: Path) -> None:
    """最近使用目录接口：记住→返回最近优先；重复抬顶；删除后不再返回。"""
    app, runtime = _app(tmp_path, [])
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.get("/api/harness/recent-dirs", headers=h)
                assert r.status == 200 and (await r.json()) == {"dirs": []}
                r = await client.post("/api/harness/recent-dirs/remember", json={"path": str(tmp_path / "alpha")}, headers=h)
                assert r.status == 200 and (await r.json())["dirs"] == [str(tmp_path / "alpha")]
                r = await client.post("/api/harness/recent-dirs/remember", json={"path": str(tmp_path / "beta")}, headers=h)
                assert (await r.json())["dirs"] == [str(tmp_path / "beta"), str(tmp_path / "alpha")]
                # 重复确认同一路径抬到顶部，不产生重复行。
                r = await client.post("/api/harness/recent-dirs/remember", json={"path": str(tmp_path / "alpha")}, headers=h)
                assert (await r.json())["dirs"] == [str(tmp_path / "alpha"), str(tmp_path / "beta")]
                # 长按删除。
                r = await client.post("/api/harness/recent-dirs/forget", json={"path": str(tmp_path / "alpha")}, headers=h)
                assert r.status == 200 and (await r.json())["dirs"] == [str(tmp_path / "beta")]
                # 空/缺 path 是 400。
                r = await client.post("/api/harness/recent-dirs/remember", json={}, headers=h)
                assert r.status == 400
                r = await client.post("/api/harness/recent-dirs/forget", json={"path": ""}, headers=h)
                assert r.status == 400

        run_async(scenario())
    finally:
        runtime.close()


def test_http_prompt_requires_model_and_cancel_works(tmp_path: Path) -> None:
    """缺少模型名返回 400 bad_request；cancel 对无运行会话返回 204。"""
    app, runtime = _app(tmp_path, [])
    try:

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.post("/api/harness/session", json={}, headers=h)
                sid = (await r.json())["session_id"]
                r = await client.post("/api/harness/prompt", json={"session_id": sid, "text": "hi"}, headers=h)
                assert r.status == 400 and (await r.json())["code"] == "bad_request"
                r = await client.post("/api/harness/cancel", json={"session_id": sid}, headers=h)
                assert r.status == 204

        run_async(scenario())
    finally:
        runtime.close()


def test_http_branch_routes_and_history_version(tmp_path: Path) -> None:
    """checkout / rewind / fork 路由可用；history 的 input 条目带 parentSeq 与 version。"""
    app, runtime = _app(tmp_path, [])
    try:
        storage = runtime.host.storage
        storage.save_cwd(1, str(tmp_path))
        storage.append_turn(1, [Record(1, None, 1, Input("first")), Record(2, 1, 1, TurnEnd(Completed()))])
        storage.rewind(1, 0, "rewind")
        storage.append_turn(1, [Record(3, None, 2, Input("second")), Record(4, 3, 2, TurnEnd(Completed()))])

        async def scenario() -> None:
            async with TestClient(TestServer(app)) as client:
                h = {"Authorization": "Bearer dev"}
                r = await client.post("/api/harness/session/history", json={"session_id": "1"}, headers=h)
                assert r.status == 200
                messages = (await r.json())["messages"]
                assert [m["kind"] for m in messages] == ["input", "turn_end"]
                first = messages[0]
                assert first["parentSeq"] is None
                assert first["version"] == {"index": 1, "count": 2, "prevSeq": 1, "nextSeq": None}

                r = await client.post("/api/harness/session/checkout", json={"session_id": "1", "seq": 1}, headers=h)
                assert r.status == 200
                history = (await (await client.post("/api/harness/session/history", json={"session_id": "1"}, headers=h)).json())["messages"]
                assert [m["kind"] for m in history] == ["input", "turn_end"] and history[0]["seq"] == 1

                r = await client.post("/api/harness/session/checkout", json={"session_id": "1", "seq": 3}, headers=h)
                assert r.status == 200
                history = (await (await client.post("/api/harness/session/history", json={"session_id": "1"}, headers=h)).json())["messages"]
                assert history[0]["seq"] == 3

                r = await client.post("/api/harness/session/rewind", json={"session_id": "1", "seq": 3}, headers=h)
                assert r.status == 200
                history = (await (await client.post("/api/harness/session/history", json={"session_id": "1"}, headers=h)).json())["messages"]
                assert [m["seq"] for m in history] == [3]

                r = await client.post("/api/harness/session/fork", json={"session_id": "1", "title": "forked"}, headers=h)
                assert r.status == 200 and (await r.json())["session_id"] == "2"
                forked = (await (await client.post("/api/harness/session/history", json={"session_id": "2"}, headers=h)).json())["messages"]
                assert [m["seq"] for m in forked] == [3]

                r = await client.post("/api/harness/session/checkout", json={"session_id": "1", "seq": 999}, headers=h)
                assert r.status == 409 and (await r.json())["code"] == "harness_conflict"
                r = await client.post("/api/harness/session/checkout", json={"session_id": "1"}, headers=h)
                assert r.status == 400
                r = await client.post("/api/harness/session/fork", json={"session_id": "1", "seq": "x"}, headers=h)
                assert r.status == 400

        run_async(scenario())
    finally:
        runtime.close()
