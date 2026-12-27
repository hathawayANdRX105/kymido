"""g2_harness_runtime.scheduler / runtime / workspace：准入、并发、恢复与目录浏览。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from g0_core.harness_types.model_contract import ModelCallError, Request, RequestConfig, Response
from g0_core.harness_types.record import (
    AgentState,
    Assistant,
    Cancelled,
    Completed,
    Control,
    Failed,
    Input,
    Observer,
    Record,
    TurnEnd,
)
from g0_core.harness_types.tool_contract import Call
from g1_harness_storage import Storage
from g1_harness_storage.checkpoint.store import Query as CheckpointQuery, Store as CheckpointStore
from g1_harness_storage.checkpoint.types import Config as CheckpointConfig, Origin as CheckpointOrigin
from g1_prompt import Prompt
from g2_harness_runtime import checkpointing
from g2_harness_runtime.agent_loop import Agent
from g2_harness_runtime.runtime import Runtime, RuntimeConfig
from g2_harness_runtime.scheduler import Scheduler, SchedulerError
from g2_harness_runtime.workspace import InvalidPath, list_directories


class UnusedModel:
    def request(self, value: Request) -> Response:
        raise ModelCallError("Failed")


class FakeModel:
    def __init__(self, responses: list[Response]) -> None:
        self.responses = list(responses)
        self.index = 0
        self.seen_configs: list[RequestConfig | None] = []

    def request(self, value: Request) -> Response:
        self.seen_configs.append(value.request_config)
        if self.index >= len(self.responses):
            raise ModelCallError("Failed")
        response = self.responses[self.index]
        self.index += 1
        return response


class FakeSession:
    def __init__(self, model: FakeModel) -> None:
        self._model = model
        self.cancelled = False
        self.closed = False

    @property
    def model(self) -> FakeModel:
        return self._model

    def cancel(self) -> None:
        self.cancelled = True

    def close(self) -> None:
        self.closed = True


class FakeFactory:
    def __init__(self, responses: list[Response]) -> None:
        self.responses = list(responses)
        self.sessions: list[FakeSession] = []
        self.configs: list[RequestConfig] = []

    def create(self, config: RequestConfig) -> FakeSession:
        self.configs.append(config)
        session = FakeSession(FakeModel(self.responses))
        self.sessions.append(session)
        return session


def _storage(tmp_path: Path) -> Storage:
    return Storage.open(str(tmp_path / "sessions.db"))


# ---- scheduler ----


def test_create_skips_registered_and_saved_ids(tmp_path: Path) -> None:
    """新会话 id 跳过已有 entries 的会话与已注册的 Agent。"""
    storage = _storage(tmp_path)
    try:
        storage.append_turn(1, [Record(1, None, 1, Input("hi"))])
        scheduler = Scheduler(storage, model=UnusedModel())
        scheduler.register(Agent(2))
        assert scheduler.create() == 3
        assert scheduler.create() == 4
    finally:
        storage.close()


def test_run_turn_injects_scheduler_context_options(tmp_path: Path) -> None:
    """调度层的压缩配置在准入时注入 Agent。"""
    storage = _storage(tmp_path)
    try:
        scheduler = Scheduler(storage, model=UnusedModel())
        from g0_core.harness_types.context_options import Options, Thresholds

        scheduler.context_options = Options(window_tokens=4096, thresholds=Thresholds(budget_reduce=0.65))
        agent_id = scheduler.create()
        scheduler.try_start_agent_turn(agent_id)
        turn = scheduler.run_turn(agent_id, "hi", Observer(), Control())
        assert type(turn.reason).__name__ == "Failed"
        scheduler.end_turn(agent_id)
        agent = scheduler.get_agent(agent_id)
        assert agent is not None
        assert agent.context_options.window_tokens == 4096
        assert agent.context_options.thresholds.budget_reduce == 0.65
    finally:
        storage.close()


def test_restore_after_rewind_continues_global_next_seq(tmp_path: Path) -> None:
    """rewind 后恢复：next_id 取 session 全局 nextIds，不撞旧分支。"""
    storage = _storage(tmp_path)
    try:
        storage.append_turn(1, [Record(1, None, 1, Input("a")), Record(2, 1, 1, TurnEnd(Completed()))])
        storage.append_turn(1, [Record(3, 2, 2, Input("old")), Record(4, 3, 2, TurnEnd(Completed()))])
        storage.rewind(1, 2, "test")
        scheduler = Scheduler(storage, model=UnusedModel())
        scheduler.restore(1)
        restored = scheduler.get_agent(1)
        assert restored is not None
        # 路径最大 seq 是 2，但旧分支已用掉 3/4：恢复必须从 5 开始。
        assert restored.next_id == 5 and restored.next_turn_id == 3
        turn = scheduler.run_turn(1, "after rewind", Observer(), Control())
        assert type(turn.reason).__name__ == "Failed"
        loaded = storage.load_history(1)
        assert [r.id for r in loaded] == [1, 2, 5, 6]
        assert loaded[2].part == Input("after rewind")
        assert loaded[3].part == TurnEnd(Failed("Failed"))
    finally:
        storage.close()


def test_try_start_agent_turn_concurrency_and_abort(tmp_path: Path) -> None:
    """并发上限可配置；同一 Agent 二次准入 Busy；abort 后恢复 idle。"""
    storage = _storage(tmp_path)
    try:
        scheduler = Scheduler(storage, model=UnusedModel(), max_concurrent_turns=2)
        first = scheduler.create()
        second = scheduler.create()
        third = scheduler.create()
        scheduler.try_start_agent_turn(first)
        scheduler.try_start_agent_turn(second)
        with pytest.raises(SchedulerError) as busy:
            scheduler.try_start_agent_turn(first)
        assert busy.value.kind == "Busy"
        with pytest.raises(SchedulerError):
            scheduler.try_start_agent_turn(third)
        scheduler.end_turn(first)
        scheduler.try_start_agent_turn(third)
        scheduler.end_turn(second)
        scheduler.end_turn(third)

        agent_id = scheduler.create()
        scheduler.try_start_agent_turn(agent_id)
        with pytest.raises(SchedulerError):
            scheduler.try_start_agent_turn(agent_id)
        scheduler.abort_agent_turn(agent_id, Cancelled())
        agent = scheduler.get_agent(agent_id)
        assert agent is not None and agent.state is AgentState.IDLE
        scheduler.try_start_agent_turn(agent_id)
        scheduler.end_turn(agent_id)
    finally:
        storage.close()


def test_scheduler_metadata_operations_reject_running_session(tmp_path: Path) -> None:
    """运行中的会话拒绝改名、归档、删除（Busy）。"""
    storage = _storage(tmp_path)
    try:
        scheduler = Scheduler(storage, model=UnusedModel())
        sid = scheduler.create()
        scheduler.set_cwd(sid, "/tmp/w")
        scheduler.try_start_agent_turn(sid)
        for action in (
            lambda: scheduler.rename_session(sid, "x"),
            lambda: scheduler.set_archived(sid, True),
            lambda: scheduler.delete_session(sid),
            lambda: scheduler.set_cwd(sid, "/tmp/other"),
        ):
            with pytest.raises(SchedulerError) as busy:
                action()
            assert busy.value.kind == "Busy"
        scheduler.abort_agent_turn(sid, Cancelled())
        scheduler.rename_session(sid, "renamed")
        assert scheduler.get_agent(sid).meta.title == "renamed"
        scheduler.set_archived(sid, True)
        assert scheduler.get_agent(sid).state is AgentState.ARCHIVED
        scheduler.set_archived(sid, False)
        assert scheduler.get_agent(sid).state is AgentState.IDLE
        scheduler.set_archived(sid, True)
        scheduler.delete_session(sid)
        assert scheduler.get_agent(sid) is None
    finally:
        storage.close()


def test_scheduler_two_sessions_run_independently(tmp_path: Path) -> None:
    """两个会话各自跑 turn 并落盘，互不覆盖。"""
    storage = _storage(tmp_path)
    try:
        scheduler = Scheduler(storage, model=UnusedModel(), max_concurrent_turns=2)
        first = scheduler.create()
        second = scheduler.create()
        scheduler.set_cwd(first, "/tmp/a")
        scheduler.set_cwd(second, "/tmp/b")
        for sid in (first, second):
            scheduler.try_start_agent_turn(sid)
            turn = scheduler.run_turn(sid, "hi", Observer(), Control())
            scheduler.end_turn(sid)
            assert type(turn.reason).__name__ == "Failed"
        for sid in (first, second):
            history = storage.load_history(sid)
            assert len(history) > 0
    finally:
        storage.close()


# ---- runtime ----


def _runtime(tmp_path: Path, factory: FakeFactory | None = None, home_dir: str | None = None) -> Runtime:
    config = RuntimeConfig(
        database_path=str(tmp_path / "sessions.db"),
        cwd=str(tmp_path),
        home_dir=home_dir if home_dir is not None else str(tmp_path),
        model_factory=factory,
    )
    return Runtime.open(config)


def test_runtime_session_lifecycle(tmp_path: Path) -> None:
    """Runtime 建会话、改名、置顶、归档、删除；运行中拒绝元数据修改。"""
    runtime = _runtime(tmp_path)
    try:
        sid = runtime.create_session()
        assert sid == 1
        status = runtime.status()
        assert status.enabled and not status.active and status.session_id is None
        runtime.rename_session(sid, "hello")
        runtime.set_pinned(sid, True)
        sessions = runtime.list_sessions()
        assert len(sessions) == 1 and sessions[0].title == "hello" and sessions[0].pinned_at is not None
        runtime.acknowledge_session(sid)
        runtime.set_archived(sid, True)
        assert runtime.is_archived(sid)
        runtime.set_archived(sid, False)
        runtime.set_archived(sid, True)
        runtime.delete_session(sid)
        assert runtime.list_sessions() == []
    finally:
        runtime.close()


def test_runtime_create_session_rejects_relative_cwd(tmp_path: Path) -> None:
    """相对 cwd 被拒绝（InvalidPath）。"""
    runtime = _runtime(tmp_path)
    try:
        with pytest.raises(SchedulerError) as exc:
            runtime.create_session(cwd="relative/path")
        assert exc.value.kind == "InvalidPath"
    finally:
        runtime.close()


def test_runtime_prompt_streams_events_and_completes(tmp_path: Path) -> None:
    """prompt 走 prepare_turn/run_prepared：完成协议收尾 completed，历史落盘。"""
    factory = FakeFactory([Response("report", tool_calls=(Call("c1", "goal", '{"action":"done"}'),))])
    runtime = _runtime(tmp_path, factory)
    try:
        sid = runtime.create_session()
        deltas: list[Any] = []
        observer = Observer(on_delta=deltas.append, on_tool=lambda e: deltas.append(("tool", e)))
        turn = runtime.prompt(sid, None, "hi", "model-x", "high", 4096, observer)
        assert isinstance(turn.reason, Completed)
        assert factory.configs[0].model == "model-x"
        assert factory.configs[0].context_window == 4096
        assert factory.configs[0].thinking.value == "high"
        assert factory.sessions[0].closed
        history = runtime.load_history(sid)
        assert [type(r.part).__name__ for r in history] == ["Input", "ToolCallPart", "ToolResultPart", "Final", "TurnEnd"]
        assert not runtime.status().active
    finally:
        runtime.close()


def test_runtime_prompt_requires_model_and_rejects_busy_session(tmp_path: Path) -> None:
    """缺少模型名 → ModelRequired；同一会话运行中再次 prompt → Busy。"""
    factory = FakeFactory([Response("", tool_calls=(Call("c1", "goal", '{"action":"done"}'),))])
    runtime = _runtime(tmp_path, factory)
    try:
        sid = runtime.create_session()
        with pytest.raises(SchedulerError) as exc:
            runtime.prompt(sid, None, "hi", "", "off", 0, Observer())
        assert exc.value.kind == "ModelRequired"

        runtime.load_session(sid)
        assert runtime.scheduler.get_agent(sid) is not None
        prepared = runtime.prepare_turn(sid, None, "m", "off", 0)
        try:
            with pytest.raises(SchedulerError) as busy:
                runtime.prepare_turn(sid, None, "m", "off", 0)
            assert busy.value.kind == "Busy"
            assert runtime.status().active and runtime.status().session_id == sid
        finally:
            runtime.abort_prepared(prepared)
        assert not runtime.status().active
    finally:
        runtime.close()


def test_runtime_prompt_rejects_archived_session(tmp_path: Path) -> None:
    """归档会话不允许开始新 turn（Conflict）。"""
    factory = FakeFactory([Response("x", tool_calls=(Call("c", "goal", '{"action":"done"}'),))])
    runtime = _runtime(tmp_path, factory)
    try:
        sid = runtime.create_session()
        runtime.load_session(sid)
        runtime.set_archived(sid, True)
        with pytest.raises(SchedulerError) as exc:
            runtime.prepare_turn(sid, None, "m", "off", 0)
        assert exc.value.kind == "Conflict"
    finally:
        runtime.close()


def test_runtime_cancel_sets_cancel_flag(tmp_path: Path) -> None:
    """cancel 置位运行中 slot 的取消位并取消模型会话。"""
    factory = FakeFactory([Response("", tool_calls=(Call("c", "goal", '{"action":"done"}'),))])
    runtime = _runtime(tmp_path, factory)
    try:
        sid = runtime.create_session()
        runtime.load_session(sid)
        prepared = runtime.prepare_turn(sid, None, "m", "off", 0)
        try:
            assert runtime.cancel(sid)
            assert prepared.slot.cancel
            assert factory.sessions[0].cancelled
            assert not runtime.cancel(999)
        finally:
            runtime.abort_prepared(prepared)
    finally:
        runtime.close()


def test_runtime_workspaces_and_directories(tmp_path: Path) -> None:
    """工作区路径必须绝对；目录浏览只列 home 内非隐藏子目录并带 hasChildren。"""
    home = tmp_path / "home"
    (home / "alpha" / "inner").mkdir(parents=True)
    (home / ".hidden").mkdir()
    (home / "beta").mkdir()
    (home / "file.txt").write_text("x", encoding="utf-8")
    runtime = _runtime(tmp_path, home_dir=str(home))
    try:
        with pytest.raises(SchedulerError) as exc:
            runtime.ensure_workspace("relative")
        assert exc.value.kind == "InvalidPath"
        workspace = runtime.ensure_workspace(str(home), "Home")
        assert workspace.path == str(home) and workspace.title == "Home"
        assert [w.path for w in runtime.list_workspaces()] == [str(home)]

        listing = runtime.list_directories()
        assert listing.home == str(home)
        assert [d.name for d in listing.dirs] == ["alpha", "beta"]
        assert listing.dirs[0].has_children and not listing.dirs[1].has_children

        inner = runtime.list_directories(str(home / "alpha"))
        assert inner.path == str(home / "alpha") and [d.name for d in inner.dirs] == ["inner"]

        with pytest.raises(InvalidPath):
            list_directories(str(home), "/etc")
        with pytest.raises(InvalidPath):
            list_directories(str(home), "relative")
    finally:
        runtime.close()


# ---- 分支与 checkpoint ----


def test_scheduler_checkout_rewind_fork_and_checkpoint(tmp_path: Path) -> None:
    """Scheduler 支持分支切换、回退、分叉、按帧恢复，并在归档前后落 checkpoint。"""
    storage = _storage(tmp_path)
    try:
        storage.save_cwd(1, str(tmp_path))
        storage.append_turn(
            1,
            [
                Record(1, None, 1, Input("a")),
                Record(2, 1, 1, Assistant("b")),
                Record(3, 2, 1, TurnEnd(Completed())),
            ],
        )
        storage.append_turn(
            1,
            [
                Record(4, 3, 2, Input("old")),
                Record(5, 4, 2, Assistant("old reply")),
                Record(6, 5, 2, TurnEnd(Completed())),
            ],
        )
        storage.rewind(1, 3, "rewind")
        storage.append_turn(
            1,
            [
                Record(7, 3, 3, Input("new")),
                Record(8, 7, 3, Assistant("new reply")),
                Record(9, 8, 3, TurnEnd(Completed())),
            ],
        )
        scheduler = Scheduler(storage, model=UnusedModel(), prompt=Prompt.of("custom system"))
        scheduler.restore_existing(1)
        agent = scheduler.get_agent(1)
        assert agent is not None and agent.prompt.text == "custom system"

        scheduler.checkout(1, 4)
        after_checkout = scheduler.get_agent(1)
        assert after_checkout is not None and after_checkout.records[3].id == 4
        scheduler.checkout(1, 7)
        assert scheduler.get_agent(1).records[3].id == 7

        store = CheckpointStore(storage)
        frame = checkpointing.save(
            store,
            1,
            checkpointing.View(record_id=3, record_count=3, turn_id=1),
            "snapshot prompt",
            CheckpointOrigin.STEP,
            1,
        )
        frames = scheduler.list_checkpoints(1)
        assert len(frames) == 1 and frames[0].config.checkpoint_id == frame.checkpoint_id
        scheduler.restore_from_checkpoint(1, frame.checkpoint_id)
        restored = scheduler.get_agent(1)
        assert restored is not None and len(restored.records) == 3 and restored.records[-1].id == 3
        with pytest.raises(SchedulerError) as missing:
            scheduler.restore_from_checkpoint(1, "missing")
        assert missing.value.kind == "CheckpointNotFound"

        scheduler.checkout(1, 7)
        forked_id = scheduler.fork_session(1, None, "forked")
        assert forked_id == 2
        forked = scheduler.get_agent(forked_id)
        assert forked is not None and len(forked.records) == 6 and forked.records[3].id == 7

        scheduler.set_archived(1, True)
        archived_entry = checkpointing.latest(store, 1)
        assert archived_entry is not None
        archived_view = checkpointing.view_of(archived_entry)
        assert archived_view is not None and archived_view.archived
        scheduler.set_archived(1, False)
        unarchived_entry = checkpointing.latest(store, 1)
        assert unarchived_entry is not None
        unarchived_view = checkpointing.view_of(unarchived_entry)
        assert unarchived_view is not None and not unarchived_view.archived

        scheduler.set_archived(1, True)
        scheduler.delete_session(1)
        assert store.list(CheckpointQuery(config=CheckpointConfig(thread_id="session/1"))) == []
    finally:
        storage.close()


def test_runtime_branch_and_checkpoint_methods(tmp_path: Path) -> None:
    """Runtime 暴露 checkout/rewind/fork/version_of/list_checkpoints/restore_from_checkpoint。"""
    path = str(tmp_path / "sessions.db")
    storage = Storage.open(path)
    try:
        storage.save_cwd(1, str(tmp_path))
        storage.append_turn(
            1,
            [
                Record(1, None, 1, Input("a")),
                Record(2, 1, 1, Assistant("b")),
                Record(3, 2, 1, TurnEnd(Completed())),
            ],
        )
        storage.rewind(1, 2, "rewind")
        storage.append_turn(1, [Record(4, 2, 2, Input("new")), Record(5, 4, 2, TurnEnd(Completed()))])
    finally:
        storage.close()

    runtime = Runtime.open(RuntimeConfig(database_path=path, cwd=str(tmp_path), prompt=Prompt.of("custom")))
    try:
        runtime.load_session(1)
        agent = runtime.scheduler.get_agent(1)
        assert agent is not None and agent.prompt.text == "custom"
        assert runtime.version_of(1, 4, "input", 2) is not None
        assert runtime.version_of(1, 1, "input", None) is not None

        runtime.checkout_session(1, 3)
        assert [r.id for r in runtime.load_history(1)] == [1, 2, 3]
        runtime.checkout_session(1, 4)
        assert [r.id for r in runtime.load_history(1)] == [1, 2, 4, 5]
        runtime.rewind_session(1, 2)
        assert [r.id for r in runtime.load_history(1)] == [1, 2]

        forked = runtime.fork_session(1, None, None)
        assert forked == 2
        assert [r.id for r in runtime.load_history(forked)] == [1, 2]

        runtime.set_archived(1, True)
        frames = runtime.list_checkpoints(1)
        assert len(frames) >= 1
        view = checkpointing.view_of(frames[0])
        assert view is not None and view.archived
        restore_frame = frames[0]
        runtime.set_archived(1, False)
        runtime.restore_from_checkpoint(1, restore_frame.config.checkpoint_id)
    finally:
        runtime.close()
