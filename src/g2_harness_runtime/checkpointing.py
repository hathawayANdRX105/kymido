"""运行时 checkpoint 映射：把会话状态投影成可寻址的快照帧。

线程 id 是 `session/<id>`，命名空间为空（会话根图）。每帧两个通道：
- `view`   tag=json：`View` 的 JSON 投影：记录边界、turn 号、next id、
            cwd、标题、归档位、压缩标记与摘要边界；
- `prompt` tag=utf8：落帧时渲染出的系统提示（渲染失败时缺省）。

`record_id` 是恢复锚点，等于 Storage 条目的 seq：`restore_from_checkpoint`
用它把 head 退回该条目，再从历史重建 Agent。检查点只标记路径，
不复制对话内容；真正的冷备份仍由 Storage 的归档快照负责。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Protocol

from g0_core.harness_types.record import Record, SessionMeta, Summary
from g1_harness_storage.checkpoint.id import now_millis
from g1_harness_storage.checkpoint.store import Store
from g1_harness_storage.checkpoint.types import (
    ChannelValue,
    Checkpoint,
    Config,
    EncodedValue,
    Entry,
    Metadata,
    Origin,
)
from g1_harness_storage.storage import Storage

NAMESPACE = ""
CHANNEL_VIEW = "view"
CHANNEL_PROMPT = "prompt"
TAG_JSON = "json"
TAG_UTF8 = "utf8"

_MAX_I32 = 2**31 - 1


class UnsupportedEncoding(Exception):
    """通道的编码 tag 不是该通道期望的格式。"""


class InvalidView(Exception):
    """`view` 通道的 JSON 不是合法的状态投影。"""


@dataclass(slots=True)
class View:
    """一帧的状态投影。字段只增不改语义：未知字段由 JSON 解码忽略。"""

    # 恢复锚点：本帧对应的最后一条 Storage 条目 seq；0 表示空会话。
    record_id: int = 0
    record_count: int = 0
    # 落帧时的 turn 号。
    turn_id: int = 0
    next_id: int = 1
    next_turn_id: int = 1
    cwd: str | None = None
    title: str | None = None
    archived: bool = False
    # 本 turn 是否发生过上下文压缩。
    compacted: bool = False
    # 最后一条压缩摘要覆盖到的记录 id。
    summary_until: int | None = None


@dataclass(slots=True)
class Frame:
    """落帧参数：turn 号、记录边界与可选的提示文本。"""

    origin: Origin = Origin.STEP
    turn_id: int = 0
    # 记录边界；None 表示取 agent 当前最后一条记录。
    record_id: int | None = None
    # 已渲染的系统提示；None 表示本帧不存提示。
    prompt: str | None = None
    compacted: bool = False
    # 覆盖归档位；None 表示取 agent 当前值。
    archived: bool | None = None


class AgentStateLike(Protocol):
    """checkpointing 需要的 Agent 只读面（避免与 agent_loop 循环依赖）。"""

    id: int
    records: list[Record]
    next_id: int
    next_turn_id: int
    cwd: str | None
    meta: SessionMeta


def thread_id(session_id: int) -> str:
    """会话对应的 checkpoint 线程 id。"""
    return f"session/{session_id}"


def step_of(turn_id: int) -> int:
    """turn 号投影到元数据的 i32 step；越界饱和，不让超大 turn 号中断落帧。"""
    if turn_id < 0:
        return 0
    return min(turn_id, _MAX_I32)


def timestamp(millis: int) -> str:
    """毫秒时间戳格式化成 RFC3339 UTC 文本；负值返回空串。"""
    if millis < 0:
        return ""
    seconds = millis // 1000
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def save(
    store: Store,
    session_id: int,
    view: View,
    prompt: str | None,
    origin: Origin,
    step: int,
) -> Config:
    """写一帧并接到该线程最新帧之后；父链只取自当前最新帧，不推断。"""
    thread = thread_id(session_id)
    parent = store.get_tuple(Config(thread_id=thread))
    parent_id = None if parent is None else parent.config.checkpoint_id
    view_text = json.dumps(asdict(view), ensure_ascii=False, separators=(",", ":"))
    values = [ChannelValue(CHANNEL_VIEW, EncodedValue(TAG_JSON, view_text.encode("utf-8")))]
    if prompt is not None:
        values.append(ChannelValue(CHANNEL_PROMPT, EncodedValue(TAG_UTF8, prompt.encode("utf-8"))))
    ts = timestamp(now_millis())
    return store.put(
        Config(thread_id=thread, checkpoint_id=parent_id),
        Checkpoint(id="", ts=ts, channel_values=tuple(values)),
        Metadata(origin=origin, step=step),
    )


def save_agent(store: Store, agent: AgentStateLike, frame: Frame) -> Config:
    """从 Agent 的当前记录落一帧。"""
    all_records = list(agent.records)
    # 显式记录边界时，视图必须停在该边界上：压缩帧的摘要还没落盘，
    # 不能把内存里多出来的记录算进这一帧。
    if frame.record_id is None:
        records = all_records
    else:
        end = len(all_records)
        while end > 0 and all_records[end - 1].id > frame.record_id:
            end -= 1
        records = all_records[:end]

    summary_until: int | None = None
    for record in reversed(records):
        if isinstance(record.part, Summary):
            summary_until = record.part.until
            break

    record_id = frame.record_id if frame.record_id is not None else (records[-1].id if records else 0)
    view = View(
        record_id=record_id,
        record_count=len(records),
        turn_id=frame.turn_id,
        next_id=agent.next_id,
        next_turn_id=agent.next_turn_id,
        cwd=agent.cwd,
        title=agent.meta.title,
        archived=frame.archived if frame.archived is not None else agent.meta.archived,
        compacted=frame.compacted,
        summary_until=summary_until,
    )
    return save(store, agent.id, view, frame.prompt, frame.origin, step_of(frame.turn_id))


def save_cold(store: Store, storage: Storage, session_id: int, archived: bool) -> Config:
    """没有内存 Agent 时从 Storage 历史落一帧（归档前后用）。"""
    records = storage.load_history(session_id)
    ids = storage.next_ids(session_id)
    last = records[-1] if records else None
    view = View(
        record_id=last.id if last is not None else 0,
        record_count=len(records),
        turn_id=last.turn_id if last is not None else 0,
        next_id=ids.seq,
        next_turn_id=ids.turn,
        archived=archived,
    )
    return save(store, session_id, view, None, Origin.UPDATE, step_of(view.turn_id))


def latest(store: Store, session_id: int) -> Entry | None:
    """该线程最新一帧。"""
    return store.get_tuple(Config(thread_id=thread_id(session_id)))


def _int_field(data: dict[str, object], key: str, default: int) -> int:
    value = data.get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise InvalidView
    return value


def _optional_str(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidView
    return value


def view_of(entry: Entry) -> View | None:
    """解码 `view` 通道；帧里没有该通道返回 None。"""
    for item in entry.checkpoint.channel_values:
        if item.channel != CHANNEL_VIEW:
            continue
        if item.value.tag != TAG_JSON:
            raise UnsupportedEncoding
        try:
            data = json.loads(item.value.data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise InvalidView from exc
        if not isinstance(data, dict):
            raise InvalidView
        raw_archived = data.get("archived", False)
        raw_compacted = data.get("compacted", False)
        if not isinstance(raw_archived, bool) or not isinstance(raw_compacted, bool):
            raise InvalidView
        raw_summary = data.get("summary_until")
        if raw_summary is not None and (not isinstance(raw_summary, int) or isinstance(raw_summary, bool) or raw_summary < 0):
            raise InvalidView
        return View(
            record_id=_int_field(data, "record_id", 0),
            record_count=_int_field(data, "record_count", 0),
            turn_id=_int_field(data, "turn_id", 0),
            next_id=_int_field(data, "next_id", 1),
            next_turn_id=_int_field(data, "next_turn_id", 1),
            cwd=_optional_str(data, "cwd"),
            title=_optional_str(data, "title"),
            archived=raw_archived,
            compacted=raw_compacted,
            summary_until=raw_summary,
        )
    return None


def prompt_of(entry: Entry) -> str | None:
    """解码 `prompt` 通道；没有返回 None。"""
    for item in entry.checkpoint.channel_values:
        if item.channel == CHANNEL_PROMPT and item.value.tag == TAG_UTF8:
            try:
                return item.value.data.decode("utf-8")
            except UnicodeDecodeError:
                return None
    return None
