"""嵌入式 Harness：持有会话、模型执行与本地 profile，协议适配器只调用公开方法。"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import dataclass

from g0_core.harness_types.context_options import Options
from g0_core.harness_types.model_contract import (
    ModelFactory,
    ModelSession,
    RequestConfig,
    Thinking,
)
from g0_core.harness_types.record import (
    Cancelled,
    Control,
    Observer,
    Record,
)
from g0_core.harness_types.tool_contract import Env, Tool
from g1_harness_storage import (
    SessionFilter,
    SessionSummary,
    Storage,
    Version,
    WorkspaceInfo,
)
from g1_harness_storage.checkpoint.types import Entry as CheckpointEntry
from g1_prompt import Prompt

from . import workspace as workspace_mod
from .agent_loop import Agent, Turn
from .scheduler import Scheduler, SchedulerError

DEFAULT_CONTEXT_WINDOW = 256_000
DEFAULT_MAX_CONCURRENT_TURNS = 128


@dataclass(slots=True)
class RuntimeConfig:
    """Harness Runtime 的启动配置。"""
    database_path: str
    cwd: str
    home_dir: str | None = None
    tools: Sequence[Tool] = ()
    model_factory: ModelFactory | None = None
    context_options: Options | None = None
    max_concurrent_turns: int = 1
    # 系统提示来源；默认静态文本，应用层可注入动态渲染。
    prompt: Prompt | None = None


@dataclass(slots=True)
class Status:
    """Harness 运行状态：是否启用、是否有运行中的 turn 与会话号。"""
    enabled: bool
    active: bool
    session_id: int | None


@dataclass(slots=True)
class TurnSlot:
    """一个运行中 turn 的共享控制面：取消位与它独占的模型会话。"""

    cancel: bool = False
    model: ModelSession | None = None


@dataclass(slots=True)
class PreparedTurn:
    """已通过准入、等待执行的 turn：会话号、请求配置、Agent 与取消槽。"""
    id: int
    config: RequestConfig
    agent: Agent
    slot: TurnSlot


class Runtime:
    """进程内 Harness 的所有者：存储、模型执行与会话操作都由这里编排。"""

    def __init__(self, storage: Storage, config: RuntimeConfig) -> None:
        self.storage = storage
        self.cwd = config.cwd
        self.home_dir = config.home_dir if config.home_dir is not None else config.cwd
        self.tools: tuple[Tool, ...] = tuple(config.tools)
        self.context_options: Options = config.context_options if config.context_options is not None else Options()
        self.max_concurrent_turns = config.max_concurrent_turns
        self.model_factory = config.model_factory
        self.prompt_source: Prompt = config.prompt if config.prompt is not None else Prompt()
        self.model_name = ""
        self.scheduler = Scheduler(
            storage,
            model=None,
            tools=self.tools,
            context_options=self.context_options,
            max_concurrent_turns=self.max_concurrent_turns,
            prompt=self.prompt_source,
        )
        self._lock = threading.RLock()
        self._turns: dict[int, TurnSlot] = {}
        self._closing = False

    @classmethod
    def open(cls, config: RuntimeConfig) -> Runtime:
        """打开 sessions.db 并构造运行时。"""
        storage = Storage.open(config.database_path)
        return cls(storage, config)

    def close(self) -> None:
        """取消运行中的 turn、关闭存储。"""
        with self._lock:
            self._closing = True
            for slot in self._turns.values():
                slot.cancel = True
                if slot.model is not None:
                    slot.model.cancel()
        self.storage.close()

    # ---- 状态与查询 ----
    def status(self) -> Status:
        """当前状态：是否启用、是否有 turn 在跑及其会话号。"""
        with self._lock:
            first = next(iter(self._turns), None)
            return Status(True, first is not None, first)

    def is_running(self, session_id: int) -> bool:
        """该会话是否有 turn 正在运行。"""
        with self._lock:
            return session_id in self._turns

    # ---- 会话与工作区 ----
    def create_session(self, cwd: str | None = None, title: str | None = None) -> int:
        """新建会话（可指定 cwd/title），返回会话号。"""
        import os

        with self._lock:
            if self._closing:
                raise SchedulerError("Busy")
            if cwd is not None and not os.path.isabs(cwd):
                raise SchedulerError("InvalidPath")
            session_id = self.scheduler.create()
            session_cwd = cwd if cwd is not None else self.cwd
            self.scheduler.set_cwd(session_id, session_cwd)
            if title:
                self.scheduler.rename_session(session_id, title)
            return session_id

    def load_session(self, session_id: int) -> None:
        """把已保存的会话载入内存（已载入则无操作）。"""
        with self._lock:
            if self._closing:
                raise SchedulerError("Busy")
            self.scheduler.restore_existing(session_id)

    def list_sessions(self, flt: SessionFilter | None = None) -> list[SessionSummary]:
        """列出会话摘要。"""
        return self.scheduler.list_sessions(flt)

    def load_history(self, session_id: int) -> list[Record]:
        """只读加载任意会话的历史，不注册 Agent。"""
        return self.scheduler.load_history(session_id)

    def restore_from_checkpoint(self, session_id: int, checkpoint_id: str) -> None:
        """把会话恢复到指定 checkpoint 帧（记录边界 + 重建 Agent）。"""
        with self._lock:
            self._require_not_running(session_id)
            self.scheduler.restore_from_checkpoint(session_id, checkpoint_id)

    def checkout_session(self, session_id: int, seq: int) -> None:
        """会话内切换分支：head 移到 `seq` 所在分支并重建 Agent。"""
        with self._lock:
            self._require_not_running(session_id)
            self.scheduler.checkout(session_id, seq)

    def rewind_session(self, session_id: int, seq: int) -> None:
        """回到当前路径上的 `seq`（0 表示空会话）并重建 Agent；旧条目保留。"""
        with self._lock:
            self._require_not_running(session_id)
            self.scheduler.rewind(session_id, seq)

    def fork_session(self, session_id: int, cutoff_seq: int | None = None, title: str | None = None) -> int:
        """会话分叉：把 `session_id` 在 `cutoff_seq` 处（含）之前的路径复制成新会话，返回新 id。"""
        with self._lock:
            self._require_not_running(session_id)
            return self.scheduler.fork_session(session_id, cutoff_seq, title)

    def version_of(self, session_id: int, seq: int, kind: str, parent: int | None) -> Version | None:
        """分支点版本信息：同父同 kind 的兄弟；只读，不加锁。"""
        return self.storage.version_of(session_id, seq, kind, parent)

    def list_checkpoints(self, session_id: int, limit: int | None = None) -> list[CheckpointEntry]:
        """列出会话的 checkpoint 帧（最新在前）。"""
        return self.scheduler.list_checkpoints(session_id, limit)

    def rename_session(self, session_id: int, title: str) -> None:
        """改标题；运行中的会话拒绝（Busy）。"""
        with self._lock:
            self._require_not_running(session_id)
            self.scheduler.rename_session(session_id, title)

    def acknowledge_session(self, session_id: int) -> None:
        """标记会话终态已读；运行中拒绝。"""
        with self._lock:
            self._require_not_running(session_id)
            self.scheduler.acknowledge_session(session_id)

    def set_archived(self, session_id: int, archived: bool) -> None:
        """归档/恢复会话；运行中拒绝。"""
        with self._lock:
            self._require_not_running(session_id)
            self.scheduler.set_archived(session_id, archived)

    def set_pinned(self, session_id: int, pinned: bool) -> None:
        """置顶/取消置顶。"""
        self.scheduler.set_pinned(session_id, pinned)

    def is_archived(self, session_id: int) -> bool:
        """会话是否已归档。"""
        return self.scheduler.is_archived(session_id)

    def delete_session(self, session_id: int) -> None:
        """删除已归档会话；运行中拒绝。"""
        with self._lock:
            self._require_not_running(session_id)
            self.scheduler.delete_session(session_id)

    def list_workspaces(self) -> list[WorkspaceInfo]:
        """列出工作区。"""
        return self.scheduler.list_workspaces()

    def ensure_workspace(self, path: str, title: str | None = None) -> WorkspaceInfo:
        """登记/复用工作区；路径必须是绝对路径。"""
        import os

        if not os.path.isabs(path):
            raise SchedulerError("InvalidPath")
        return self.scheduler.ensure_workspace(path, title)

    def list_directories(self, path: str | None = None) -> workspace_mod.Listing:
        """浏览 home 内的子目录。"""
        return workspace_mod.list_directories(self.home_dir, path)

    # ---- 最近使用的目录 ----
    def remember_recent_dir(self, path: str) -> None:
        """记录最近使用的目录（抽屉里确认时调用）。"""
        self.scheduler.remember_recent_dir(path)

    def list_recent_dirs(self) -> list[str]:
        """最近使用的目录路径，最近使用优先。"""
        return self.scheduler.list_recent_dirs()

    def forget_recent_dir(self, path: str) -> bool:
        """从最近使用列表删除一个目录；返回是否删到了行。"""
        return self.scheduler.forget_recent_dir(path)

    # ---- turn 准入与执行 ----
    def prepare_turn(
        self,
        session_id: int,
        cwd: str | None,
        model_name: str,
        thinking: str,
        context_window: int,
    ) -> PreparedTurn:
        """校验并占位一个 turn（会话互斥、并发上限、模型会话），返回 PreparedTurn。"""
        import os

        if cwd is not None and not os.path.isabs(cwd):
            raise SchedulerError("InvalidPath")
        if not model_name and not self.model_name:
            raise SchedulerError("ModelRequired")
        if self.model_factory is None:
            raise SchedulerError("ModelRequired")
        effort = Thinking.parse(thinking) or Thinking.OFF
        window = context_window if 0 < context_window <= 2**32 - 1 else DEFAULT_CONTEXT_WINDOW
        request_config = RequestConfig(model=model_name or None, context_window=window, thinking=effort)
        try:
            session = self.model_factory.create(request_config)
        except Exception as exc:  # noqa: BLE001 - 工厂失败统一映射
            raise SchedulerError("ModelRequired") from exc
        slot = TurnSlot(model=session)

        with self._lock:
            if self._closing or session_id in self._turns:
                session.close()
                raise SchedulerError("Busy")
            self.scheduler.restore_existing(session_id)
            if self.scheduler.is_archived(session_id):
                session.close()
                raise SchedulerError("Conflict")
            if cwd is not None:
                self.scheduler.set_cwd(session_id, cwd)
            try:
                self.scheduler.try_start_agent_turn(session_id)
            except Exception:
                session.close()
                raise
            self._turns[session_id] = slot
            agent = self.scheduler.get_agent(session_id)
            if agent is None:
                del self._turns[session_id]
                self.scheduler.abort_agent_turn(session_id, Cancelled())
                session.close()
                raise SchedulerError("AgentNotFound")
        return PreparedTurn(session_id, request_config, agent, slot)

    def run_prepared(self, prepared: PreparedTurn, text: str, observer: Observer) -> Turn:
        """执行已占位的 turn 并在结束时释放占位。"""
        try:
            agent = prepared.agent
            assert prepared.slot.model is not None
            model = prepared.slot.model.model
            control = Control(
                cancelled=lambda: prepared.slot.cancel,
                model_config=prepared.config,
            )
            env = Env(agent.cwd or ".")
            return agent.run_turn(model, self.tools, text, observer, control, env)
        finally:
            self._release_turn(prepared)

    def abort_prepared(self, prepared: PreparedTurn) -> None:
        """放弃已占位的 turn（回滚 Agent 占用与并发槽）。"""
        self.scheduler.abort_agent_turn(prepared.id, Cancelled())
        self._release_turn(prepared)

    def prompt(
        self,
        session_id: int,
        cwd: str | None,
        text: str,
        model_name: str,
        thinking: str,
        context_window: int,
        observer: Observer,
    ) -> Turn:
        """一步完成 prepare + run：发起一个 turn。"""
        prepared = self.prepare_turn(session_id, cwd, model_name, thinking, context_window)
        return self.run_prepared(prepared, text, observer)

    def cancel(self, session_id: int) -> bool:
        """置位该会话运行中 turn 的取消位；没有则返回 False。"""
        with self._lock:
            slot = self._turns.get(session_id)
            if slot is None:
                return False
            slot.cancel = True
            if slot.model is not None:
                slot.model.cancel()
            return True

    def _release_turn(self, prepared: PreparedTurn) -> None:
        with self._lock:
            self._turns.pop(prepared.id, None)
            self.scheduler.end_turn(prepared.id)
        if prepared.slot.model is not None:
            prepared.slot.model.close()

    def _require_not_running(self, session_id: int) -> None:
        if self._closing or session_id in self._turns:
            raise SchedulerError("Busy")
