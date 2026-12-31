"""Scheduler：持有 Agent 与运行中集合，负责准入、恢复与元数据操作。

工作流（Agent.run）与调度（本结构）分离：Scheduler 只做准入和簿记，不感知
turn 内容；所有公开方法在锁内执行，turn 执行期间不持锁。
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence


from g0_core.harness_types.context_options import Options
from g0_core.harness_types.model_contract import Model
from g0_core.harness_types.record import AgentState, Control, Observer, Record, Snapshot, StopReason
from g0_core.harness_types.tool_contract import Env, Tool
from g1_harness_storage import (
    SessionFilter,
    SessionNotFound,
    SessionSummary,
    Storage,
    WorkspaceInfo,
)
from g1_harness_storage.checkpoint.serde import InvalidEncoding
from g1_harness_storage.checkpoint.store import InvalidArgument, Query, Store as CheckpointStore
from g1_harness_storage.checkpoint.types import (
    Config as CheckpointConfig,
    Entry as CheckpointEntry,
    Origin as CheckpointOrigin,
)
from g1_harness_tools.assembly.gating import FLAG_COMPACTED, ToolGate, ToolsetSpec
from g1_harness_tools.done import DoneTool
from g1_harness_tools.goal import GoalTool, focus_budget_reason
from g1_harness_tools.help import HelpTool
from g1_harness_tools.session_history import SESSION_HISTORY_NAME, SessionHistoryTool
from g1_prompt import registry as prompt_registry
from g1_prompt import Prompt

from . import checkpointing
from .agent_loop import Agent, AgentError, Turn
from .checkpointing import Frame as CheckpointFrame
from .middleware.pipeline import default_stages

_LOGGER = logging.getLogger(__name__)


def build_default_toolset_spec(
    agent_id: int,
    storage: Storage,
    options: Options | None = None,
    records: Callable[[], list[Record]] | None = None,
) -> ToolsetSpec:
    """默认工具集声明：goal 与 done 恒在（不声明门控）；session_history 由压缩状态解锁。

    静态工具由调用方在 run 时传入；spec 只带额外工具与门控规则。历史与分段
    读取都走 Storage（延迟求值，工具被调用时才读库）。goal 是双层任务声明
    （主线目标 + 任务焦点），无条件可用：gates 里没有它的条目，默认放行。
    阶段链在这里组装（g2 侧：拦截器与调度器同居一层，见 middleware/）：
    主会话不带白名单（RiskGuard(None)）+ LoopGuard + FocusGuard（focus 预算检查：
    读 segments 的 active focus 与 records 的工具调用数，options 提供预算/延长上限；
    options 或 records 缺省时不做预算检查）。
    """

    def history_loader() -> list[Record]:
        """当前活动路径的记录：优先 agent 的活 records（turn 进行中还没落盘）。"""
        if records is not None:
            return list(records())
        return storage.load_history(agent_id)

    budget = options.focus_budget_tools if options is not None else 30
    extend_max = options.focus_extend_tools if options is not None else 20

    def focus_status() -> str | None:
        """active focus 超预算时的拒绝文本；没超/没 active focus 返回 None。"""
        if options is None or records is None:
            return None
        return focus_budget_reason(storage, agent_id, records(), budget, extend_max, prompts=prompt_registry)

    def live_head() -> int:
        """当前会话 head：agent.records 的最后一条（turn 进行中还没落盘）。"""
        if records is None:
            return storage.next_ids(agent_id).seq - 1
        loaded = records()
        return loaded[-1].id if loaded else 0

    return ToolsetSpec(
        tools=(),
        extra_tools=(
            GoalTool(storage, agent_id, extend_max=extend_max, head=live_head, budget_tools=budget, prompts=prompt_registry),
            # done：结束会话的显式声明，常驻工具，不走门控（简单对话直接 done）。
            DoneTool(storage, agent_id, head=live_head, prompts=prompt_registry),
            SessionHistoryTool(history_loader, prompts=prompt_registry),
            # help：常驻工具，不走门控（不受压缩状态影响）。
            HelpTool(prompts=prompt_registry),
        ),
        gates=(
            ToolGate(name=SESSION_HISTORY_NAME, requires=frozenset({FLAG_COMPACTED})),
        ),
        middlewares=default_stages(focus_status=focus_status),
    )


class SchedulerError(Exception):
    """Scheduler 级错误：AgentExists / AgentNotFound / Busy / NotRegistered / ModelUnavailable / CheckpointNotFound / CheckpointInvalid。"""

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
        prompt: Prompt | None = None,
    ) -> None:
        self.storage = storage
        self.model = model
        self.tools: tuple[Tool, ...] = tuple(tools)
        self.context_options: Options = context_options if context_options is not None else Options()
        self.max_concurrent_turns = max_concurrent_turns
        # 系统提示来源，注册 Agent 时注入；默认静态文本。
        self.prompt: Prompt = prompt if prompt is not None else Prompt()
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
        """归档/恢复会话；运行中或 Agent 处于工作态时拒绝。

        归档会清空热历史，因此归档前、解档后各落一帧 checkpoint 作为恢复点；
        幂等转移不落帧。
        """
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            agent = self._agents.get(agent_id)
            if agent is not None and agent.state not in (AgentState.IDLE, AgentState.ARCHIVED):
                raise SchedulerError("Busy")
            # 幂等转移不落帧：已归档时热历史为空，冷帧会写成 record_id=0。
            currently = self.storage.session_archived(agent_id)
            if archived and not currently:
                self._save_checkpoint(agent_id, True)
            try:
                self.storage.set_archived(agent_id, archived)
            except Exception:
                # 归档失败时热历史还在：补一帧声明实际状态，避免恢复点说谎。
                if archived and not currently:
                    self._save_checkpoint(agent_id, False)
                raise
            if not archived and currently:
                self._save_checkpoint(agent_id, False)
            if agent is not None:
                agent.set_archived(archived)

    def set_pinned(self, agent_id: int, pinned: bool) -> None:
        """置顶/取消置顶。"""
        self.storage.set_pinned(agent_id, pinned)

    def is_archived(self, agent_id: int) -> bool:
        """会话是否已归档。"""
        return self.storage.session_archived(agent_id)

    def delete_session(self, agent_id: int) -> None:
        """删除已归档会话并清掉内存 Agent；运行中拒绝。checkpoint 线程随会话一起删除。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            self.storage.delete_session(agent_id)
            try:
                CheckpointStore(self.storage).delete_thread(checkpointing.thread_id(agent_id))
            except Exception as exc:  # noqa: BLE001 - 孤儿帧不影响会话
                _LOGGER.warning("checkpoint delete failed: %s", exc)
            self._agents.pop(agent_id, None)

    def list_workspaces(self) -> list[WorkspaceInfo]:
        """列出工作区。"""
        return self.storage.list_workspaces()

    def ensure_workspace(self, path: str, title: str | None = None) -> WorkspaceInfo:
        """登记/复用工作区。"""
        return self.storage.ensure_workspace(path, title)

    def remember_recent_dir(self, path: str) -> None:
        """把目录抬到最近使用列表顶部（超出上限的老条目顺带剪掉）。"""
        self.storage.remember_recent_dir(path)

    def list_recent_dirs(self) -> list[str]:
        """最近使用的目录路径，最近使用优先。"""
        return self.storage.list_recent_dirs()

    def forget_recent_dir(self, path: str) -> bool:
        """从最近使用列表删掉一个目录。"""
        return self.storage.forget_recent_dir(path)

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
        # 系统提示由调度层统一注入：create/restore/register 三条路径一致。
        agent.prompt = self.prompt
        # 条件解锁工具集：静态工具全量 + session_history 按压缩状态解锁；
        # FocusGuard 的预算回调读该 agent 的 records 与调度层的 context_options。
        agent.toolset_spec = build_default_toolset_spec(
            agent.id, self.storage, options=self.context_options, records=lambda: agent.records,
        )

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

    # ---- 分支与 checkpoint ----
    def checkout(self, agent_id: int, seq: int) -> None:
        """会话内切换分支：head 移到 `seq` 所在分支的叶子并重建 Agent。旧分支条目保留。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            self.storage.checkout(agent_id, seq, "branch")
            self._agents.pop(agent_id, None)
            self._restore_locked(agent_id)

    def rewind(self, agent_id: int, seq: int) -> None:
        """回到当前路径上的 `seq`（0 表示空会话）并重建 Agent；旧条目保留。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            self.storage.rewind(agent_id, seq, "rewind")
            self._agents.pop(agent_id, None)
            self._restore_locked(agent_id)

    def fork_session(self, agent_id: int, cutoff_seq: int | None, title: str | None) -> int:
        """会话分叉：把 `agent_id` 在 `cutoff_seq` 处的路径复制成新会话并返回新 id。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            target_id = self._allocate_id_locked()
            self.storage.fork_session(agent_id, target_id, cutoff_seq, title)
            self._restore_locked(target_id)
            agent = self._agents.get(target_id)
            if agent is not None:
                try:
                    checkpointing.save_agent(
                        CheckpointStore(self.storage),
                        agent,
                        CheckpointFrame(origin=CheckpointOrigin.UPDATE),
                    )
                except Exception as exc:  # noqa: BLE001 - checkpoint 失败不影响分叉
                    _LOGGER.warning("checkpoint fork failed: %s", exc)
            return target_id

    def restore_from_checkpoint(self, agent_id: int, checkpoint_id: str) -> None:
        """把会话恢复到指定 checkpoint 帧：先解档（归档清空了热历史），再把 head 退到该帧的记录边界并重建 Agent。"""
        with self._lock:
            if agent_id in self._running:
                raise SchedulerError("Busy")
            store = CheckpointStore(self.storage)
            thread = checkpointing.thread_id(agent_id)
            try:
                entry = store.get_tuple(CheckpointConfig(thread_id=thread, checkpoint_id=checkpoint_id))
            except (InvalidArgument, InvalidEncoding) as exc:
                raise SchedulerError("CheckpointInvalid") from exc
            if entry is None:
                raise SchedulerError("CheckpointNotFound")
            try:
                view = checkpointing.view_of(entry)
            except (checkpointing.UnsupportedEncoding, checkpointing.InvalidView) as exc:
                raise SchedulerError("CheckpointInvalid") from exc
            if view is None:
                raise SchedulerError("CheckpointInvalid")

            # 归档会话的历史在冷文件里，先解档再回退；回退失败时把归档标记放回去。
            was_archived = self.storage.session_archived(agent_id)
            if was_archived:
                self.storage.set_archived(agent_id, False)
            try:
                if view.record_id == 0:
                    # 空会话帧只能恢复到没有历史的会话。
                    if self.storage.has_history(agent_id):
                        raise SchedulerError("CheckpointInvalid")
                else:
                    history = self.storage.load_history(agent_id)
                    head = history[-1].id if history else 0
                    if view.record_id > head:
                        raise SchedulerError("CheckpointInvalid")
                    if view.record_id < head:
                        self.storage.rewind(agent_id, view.record_id, "checkpoint")
            except SchedulerError:
                self._rearchive(agent_id, was_archived)
                raise
            except Exception as exc:  # noqa: BLE001 - 恢复失败时重新归档
                self._rearchive(agent_id, was_archived)
                raise SchedulerError("CheckpointInvalid") from exc

            self._agents.pop(agent_id, None)
            self._restore_locked(agent_id)
            # 解档并重建成功后补一帧，避免最新帧仍声称 archived。
            if was_archived:
                self._save_checkpoint(agent_id, False)

    def _rearchive(self, agent_id: int, was_archived: bool) -> None:
        """解档后失败时恢复归档位；已经回退过历史则不再调用。"""
        if not was_archived:
            return
        try:
            self.storage.set_archived(agent_id, True)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("checkpoint rearchive failed: %s", exc)

    def list_checkpoints(self, agent_id: int, limit: int | None = None) -> list[CheckpointEntry]:
        """列出会话的 checkpoint 帧（最新在前）。"""
        store = CheckpointStore(self.storage)
        query = Query(
            config=CheckpointConfig(thread_id=checkpointing.thread_id(agent_id)),
            limit=limit,
        )
        try:
            return store.list(query)
        except (InvalidArgument, InvalidEncoding) as exc:
            raise SchedulerError("CheckpointInvalid") from exc

    def _save_checkpoint(self, agent_id: int, archived: bool) -> None:
        """落一帧 checkpoint；失败只记录，不影响归档等主流程。"""
        store = CheckpointStore(self.storage)
        try:
            agent = self._agents.get(agent_id)
            if agent is not None:
                turn_id = agent.next_turn_id - 1 if agent.next_turn_id > 0 else 0
                checkpointing.save_agent(
                    store,
                    agent,
                    CheckpointFrame(origin=CheckpointOrigin.UPDATE, turn_id=turn_id, archived=archived),
                )
            else:
                checkpointing.save_cold(store, self.storage, agent_id, archived)
        except Exception as exc:  # noqa: BLE001 - checkpoint 失败不影响主流程
            _LOGGER.warning("checkpoint save failed: %s", exc)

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
            agent_id = self._allocate_id_locked()
            self._register_locked(Agent(agent_id))
            return agent_id

    def _allocate_id_locked(self) -> int:
        """找一个未被内存、归档或历史占用的下一个会话 id。"""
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
