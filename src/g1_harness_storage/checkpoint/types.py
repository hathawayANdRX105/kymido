"""Checkpoint 数据形状：线程/命名空间下的状态快照、元数据与中间写入。

与上下文压缩的检查点（`Part.summary`）不同：这里描述的是可寻址、
可回溯的状态快照序列，不参与对话历史的发送视图，也不改写任何记录。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

Version = int | float | str


class Origin(StrEnum):
    """快照来源；持久化文本与枚举名不同（step → loop、copy → fork）。"""

    INPUT = "input"
    STEP = "step"
    UPDATE = "update"
    COPY = "copy"

    def text(self) -> str:
        """落库的稳定文本。"""
        return _ORIGIN_TEXT[self]

    @classmethod
    def parse(cls, value: str) -> Origin | None:
        """从持久化文本还原；未知值返回 None。"""
        return _TEXT_ORIGIN.get(value)


_ORIGIN_TEXT: dict[Origin, str] = {
    Origin.INPUT: "input",
    Origin.STEP: "loop",
    Origin.UPDATE: "update",
    Origin.COPY: "fork",
}
_TEXT_ORIGIN: dict[str, Origin] = {text: origin for origin, text in _ORIGIN_TEXT.items()}


@dataclass(frozen=True, slots=True)
class EncodedValue:
    """已编码的一段值：tag 描述编码方式，data 是编码后的内容。"""

    tag: str
    data: bytes


@dataclass(frozen=True, slots=True)
class Config:
    """快照地址：线程 + 命名空间 + 可选快照 id；checkpoint_id=None 表示该命名空间最新一帧。"""

    thread_id: str
    namespace: str = ""
    checkpoint_id: str | None = None


@dataclass(frozen=True, slots=True)
class ChannelValue:
    """一个通道当前的值。"""

    channel: str
    value: EncodedValue


@dataclass(frozen=True, slots=True)
class ChannelVersion:
    """一个通道当前的版本号（整数、浮点或文本，均单调可比）。"""

    channel: str
    version: Version


@dataclass(frozen=True, slots=True)
class SeenVersions:
    """某个节点见过的各通道版本。"""

    node: str
    versions: tuple[ChannelVersion, ...] = ()


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """一帧状态快照；ts 仅供展示，排序永远只看 id。"""

    format_version: int = 2
    id: str = ""
    ts: str = ""
    channel_values: tuple[ChannelValue, ...] = ()
    channel_versions: tuple[ChannelVersion, ...] = ()
    versions_seen: tuple[SeenVersions, ...] = ()
    updated_channels: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class Parent:
    """元数据里记录的父帧（命名空间 + 快照 id）。"""

    namespace: str
    checkpoint_id: str


@dataclass(frozen=True, slots=True)
class Metadata:
    """一帧的元数据：来源、步号、父帧与可选运行标识。"""

    origin: Origin = Origin.STEP
    step: int = 0
    parents: tuple[Parent, ...] = ()
    run_id: str | None = None


@dataclass(frozen=True, slots=True)
class Write:
    """已落库的中间写入（对外形状）。"""

    task_id: str
    channel: str
    value: EncodedValue


@dataclass(frozen=True, slots=True)
class WriteInput:
    """写入请求：序号由调用顺序决定，控制类通道映射到负序号。"""

    channel: str
    value: EncodedValue


@dataclass(frozen=True, slots=True)
class Entry:
    """一次查询返回的完整帧：地址、快照、元数据、父地址与中间写入。"""

    config: Config
    checkpoint: Checkpoint
    metadata: Metadata
    parent_config: Config | None = None
    pending_writes: tuple[Write, ...] = ()


@dataclass(frozen=True, slots=True)
class WriteSortKey:
    """中间写入的排序键：任务路径、任务 id、批内序号。"""

    task_path: str
    task_id: str
    idx: int


def writes_sort_key(task_path: str, task_id: str, idx: int) -> WriteSortKey:
    """构造写入排序键。"""
    return WriteSortKey(task_path, task_id, idx)


def write_sort_less_than(left: WriteSortKey, right: WriteSortKey) -> bool:
    """按 `(task_path, task_id, idx)` 升序比较。"""
    return (left.task_path, left.task_id, left.idx) < (right.task_path, right.task_id, right.idx)
