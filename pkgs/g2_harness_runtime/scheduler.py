"""Scheduler：持有 Agent 与运行中集合，负责准入、恢复与元数据操作。

工作流（Agent.run）与调度（本结构）分离：Scheduler 只做准入和簿记，不感知
turn 内容；所有公开方法在锁内执行，turn 执行期间不持锁。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from typing import Any

from g0_core.harness_types.context_options import Options
from g0_core.harness_types.model_contract import Model, RequestConfig
from g0_core.harness_types.record import Cancelled, Control, Observer, Record, Snapshot, StopReason
from g0_core.harness_types.tool_contract import Env, Tool
from g1_harness_storage import (
    SessionFilter,
    SessionNotFound,
    SessionNotArchived,
    SessionSummary,
    Storage,
    WorkspaceInfo,
)

from .agent_loop import Agent, AgentError, Turn


class SchedulerError(Exception):
    """Scheduler 级错误：AgentExists / AgentNotFound / IdSpaceExhausted / Busy / NotRegistered / ModelUnavailable。"""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class Scheduler:
    """调度器：持有 Agent 与运行中集合，负责准入、恢复与元数据操作。"""
    def __init__(
        self,
        storage: Storage,
        model: Model | None = None,
        tools: Sequence[Tool] = (),
        context_options: Options | None = None,
        max_concurrent_turns: int = 1,
    ) -> None:
        self.storage = storage
        self.model = model
        self.tools: tuple[Tool, ...] = tuple(tools)
        self.context_options: Options = context_options if context_options is not None else Options()
        self.max_concurrent_turns = max_concurrent_turns
        self._lock = threading.RLock()
        self._agents: dict[int, Agent] = {}
        self._running: set[int] = set()
        self._next_agent_id = 1

    # ---- 查询 ----
    def get_agent(self, agent_id: int) -> Agent | None:
        """取已注册的 Agent；不存在返回 None。"""
        with self._lock:
            return self._agents.get(agent_id)

    def agent_snapshot(self, agent_id: int) -> Snapshot | None:
        """读取 Agent 的状态快照。"""
        with self._lock:
            agent = self._agents.get(agent_id)
            return None if agent is None else agent.snapshot()

    def is_running(self, agent_id: int) -> bool:
        """该会话是否有 turn 正在运行。"""
        with self._lock:
            return agent_id in self._running

    def cwd_of(self, agent_id: int) -> str:
        """会话工作目录；未设置时回落到进程 cwd。"""
        with self._lock:
            agent = self._agents.get(agent_id)
            return agent.cwd if agent is not None and agent.cwd else "."

    # ---- 元数据 ----
    def set_cwd(self, agent_id: int, cwd: str) -> None:
        """设置并落盘会话工作目录；运行中拒绝。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            self.storage.save_cwd(agent_id, cwd)
            agent = self._agents.get(agent_id)
            if agent is not None:
                agent.set_cwd(cwd)

    def list_sessions(self, flt: SessionFilter | None = None) -> list[SessionSummary]:
        """列出会话摘要。"""
        return self.storage.list_sessions(flt)

    def load_history(self, agent_id: int) -> list[Record]:
        """只读加载会话历史。"""
        return self.storage.load_history(agent_id)

    def rename_session(self, agent_id: int, title: str) -> None:
        """改标题；运行中拒绝。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            self.storage.rename_session(agent_id, title)
            agent = self._agents.get(agent_id)
            if agent is not None:
                agent.set_title(title)

    def acknowledge_session(self, agent_id: int) -> None:
        """标记终态已读；运行中拒绝。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            self.storage.acknowledge_session(agent_id)
            agent = self._agents.get(agent_id)
            if agent is not None:
                agent.acknowledge()

    def set_archived(self, agent_id: int, archived: bool) -> None:
        """归档/恢复会话；运行中或 Agent 处于工作态时拒绝。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            agent = self._agents.get(agent_id)
            if agent is not None:
                from g0_core.harness_types.record import AgentState

                if archived and agent.state not in (AgentState.IDLE, AgentState.ARCHIVED):
                    raise SchedulerError("Busy")
                if not archived and agent.state not in (AgentState.IDLE, AgentState.ARCHIVED):
                    raise SchedulerError("Busy")
            self.storage.set_archived(agent_id, archived)
            if agent is not None:
                agent.set_archived(archived)

    def set_pinned(self, agent_id: int, pinned: bool) -> None:
        """置顶/取消置顶。"""
        self.storage.set_pinned(agent_id, pinned)

    def is_archived(self, agent_id: int) -> bool:
        """会话是否已归档。"""
        return self.storage.session_archived(agent_id)

    def delete_session(self, agent_id: int) -> None:
        """删除已归档会话并清掉内存 Agent；运行中拒绝。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            self.storage.delete_session(agent_id)
            self._agents.pop(agent_id, None)

    def list_workspaces(self) -> list[WorkspaceInfo]:
        """列出工作区。"""
        return self.storage.list_workspaces()

    def ensure_workspace(self, path: str, title: str | None = None) -> WorkspaceInfo:
        """登记/复用工作区。"""
        return self.storage.ensure_workspace(path, title)

    # ---- 注册与恢复 ----
    def register(self, agent: Agent) -> None:
        """注册 Agent（turn 落盘由 Agent 自己做）。"""
        with self._lock:
            self._register_locked(agent)

    def _register_locked(self, agent: Agent) -> None:
        if agent.id in self._agents:
            raise SchedulerError("AgentExists")
        agent.storage = self.storage
        self._agents[agent.id] = agent

    def _restore_locked(self, agent_id: int) -> None:
        if agent_id in self._agents:
            return
        records = self.storage.load_history(agent_id)
        agent = Agent.restore(agent_id, records)
        ids = self.storage.next_ids(agent_id)
        # seq 是 session 全局单调的：切回旧分支后另一条分支可能用掉了更大的 seq。
        agent.next_id = max(agent.next_id, ids.seq)
        agent.next_turn_id = max(agent.next_turn_id, ids.turn)
        try:
            agent.meta.archived = self.storage.session_archived(agent_id)
        except Exception:  # noqa: BLE001 - 会话行尚未建立时按未归档处理
            agent.meta.archived = False
        if agent.meta.archived:
            from g0_core.harness_types.record import AgentState

            agent.state = AgentState.ARCHIVED
        self._register_locked(agent)

    def restore(self, agent_id: int) -> None:
        """从磁盘历史恢复 Agent 并注册；已注册则直接返回（幂等）。"""
        with self._lock:
            self._restore_locked(agent_id)

    def restore_existing(self, agent_id: int) -> None:
        """恢复已保存的会话；会话不存在时抛 SessionNotFound。"""
        with self._lock:
            if agent_id in self._agents:
                return
            self.storage.session_archived(agent_id)  # 不存在会抛 SessionNotFound
            self._restore_locked(agent_id)

    # ---- 准入与调度 ----
    def try_start_agent_turn(self, agent_id: int) -> None:
        """turn 准入：同一 Agent 互斥且受全局并发上限约束，成功后必须 end_turn。"""
        with self._lock:
            agent = self._agents.get(agent_id)
            if agent is None:
                raise SchedulerError("AgentNotFound")
            if agent_id in self._running:
                raise SchedulerError("Busy")
            if len(self._running) >= self.max_concurrent_turns:
                raise SchedulerError("Busy")
            try:
                agent.begin_turn()
            except AgentError as exc:
                raise SchedulerError(exc.kind) from exc
            self._running.add(agent_id)
            agent.context_options = self.context_options

    def end_turn(self, agent_id: int) -> None:
        """worker 收尾：释放该会话的并发槽。"""
        with self._lock:
            self._running.discard(agent_id)

    def abort_agent_turn(self, agent_id: int, reason: StopReason) -> None:
        """准入后的失败路径：回滚 Agent 占用并释放并发槽。"""
        with self._lock:
            agent = self._agents.get(agent_id)
            if agent is not None:
                agent.abort_turn(reason)
            self._running.discard(agent_id)

    def cancel_turn(self, agent_id: int) -> bool:
        """置位该会话当前 turn 的取消位；没有返回 False。"""
        with self._lock:
            agent = self._agents.get(agent_id)
            return False if agent is None else agent.cancel()

    def create(self) -> int:
        """新建一个空 Agent 并注册，返回它的 id。跳过已注册或已保存的会话 id。"""
        with self._lock:
            agent_id = self._next_agent_id
            while True:
                persisted = False
                try:
                    self.storage.session_archived(agent_id)
                    persisted = True
                except SessionNotFound:
                    persisted = False
                taken = agent_id in self._agents or persisted or self.storage.has_history(agent_id)
                if not taken:
                    self._register_locked(Agent(agent_id))
                    self._next_agent_id = agent_id + 1
                    return agent_id
                agent_id += 1

    def run_turn(
        self,
        agent_id: int,
        input_text: str,
        observer: Observer,
        control: Control,
        env_cwd: str | None = None,
    ) -> Turn:
        """单线程路径的 turn 入口：解析 Agent 后交给它执行并落盘。"""
        with self._lock:
            agent = self._agents.get(agent_id)
            if agent is None:
                raise SchedulerError("AgentNotFound")
            model = self.model
            if model is None:
                raise SchedulerError("ModelUnavailable")
            cwd = env_cwd if env_cwd is not None else (agent.cwd or ".")
        return agent.run_turn(model, self.tools, input_text, observer, control, Env(cwd))
