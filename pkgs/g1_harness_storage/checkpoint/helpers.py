"""Checkpoint 构造辅助：只做数据形状的合并与补全，不接触存储。

与 `store.Store.put` 的分工：`put` 负责地址、父链与持久化；本模块负责在调用方
已有上一帧时生成下一帧（合并通道值、合并通道版本、标记本轮更新的通道）。
"""

from __future__ import annotations

from collections.abc import Sequence

from .types import ChannelValue, ChannelVersion, Checkpoint, EncodedValue, Metadata, Origin, Version


def empty_checkpoint(checkpoint_id: str = "") -> Checkpoint:
    """空快照；`id` 可为空串，交给 `Store.put` 生成 UUID6。"""
    return Checkpoint(id=checkpoint_id)


def empty_metadata(origin: Origin = Origin.STEP, step: int = 0) -> Metadata:
    """空元数据：只带来源与步号。"""
    return Metadata(origin=origin, step=step)


def version_of(checkpoint: Checkpoint, channel: str) -> Version | None:
    """通道当前版本；没有该通道返回 None。"""
    for item in checkpoint.channel_versions:
        if item.channel == channel:
            return item.version
    return None


def value_of(checkpoint: Checkpoint, channel: str) -> EncodedValue | None:
    """通道当前值；没有该通道返回 None。"""
    for item in checkpoint.channel_values:
        if item.channel == channel:
            return item.value
    return None


def create_checkpoint(
    previous: Checkpoint | None,
    checkpoint_id: str,
    ts: str,
    channel_values: Sequence[ChannelValue],
    new_versions: Sequence[ChannelVersion],
) -> Checkpoint:
    """从上一帧生成下一帧：同名通道覆盖，旧通道保留，new_versions 记为 updated。"""
    prior = previous if previous is not None else empty_checkpoint(checkpoint_id)
    values_by_channel: dict[str, ChannelValue] = {item.channel: item for item in prior.channel_values}
    for item in channel_values:
        values_by_channel[item.channel] = item
    versions_by_channel: dict[str, ChannelVersion] = {item.channel: item for item in prior.channel_versions}
    for item in new_versions:
        versions_by_channel[item.channel] = item
    return Checkpoint(
        format_version=prior.format_version,
        id=checkpoint_id,
        ts=ts,
        channel_values=tuple(values_by_channel.values()),
        channel_versions=tuple(versions_by_channel.values()),
        versions_seen=prior.versions_seen,
        updated_channels=tuple(item.channel for item in new_versions),
    )
