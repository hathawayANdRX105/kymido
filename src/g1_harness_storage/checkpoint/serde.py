"""Checkpoint 与元数据的 JSON 编解码。

值的编码用 (tag, bytes) 二元组，bytes 在 JSON 里是 base64。
"""

from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from .types import (
    ChannelValue,
    ChannelVersion,
    Checkpoint,
    EncodedValue,
    Metadata,
    Origin,
    Parent,
    SeenVersions,
)


class InvalidEncoding(Exception):
    """Checkpoint / 元数据 JSON 或 base64 编码非法。"""


def encode_blob(data: bytes) -> str:
    """二进制值编码为 base64 文本。"""
    return base64.b64encode(data).decode("ascii")


def decode_blob(text: str) -> bytes:
    """base64 文本解码回二进制；非法抛 InvalidEncoding。"""
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidEncoding("invalid base64") from exc


def _version_to_dto(item: ChannelVersion) -> dict[str, Any]:
    version = item.version
    if isinstance(version, bool):
        raise InvalidEncoding("invalid version")
    if isinstance(version, int):
        return {"channel": item.channel, "kind": "int", "integer": version}
    if isinstance(version, float):
        return {"channel": item.channel, "kind": "float", "number": version}
    return {"channel": item.channel, "kind": "text", "text": version}


def _version_from_dto(item: object) -> ChannelVersion:
    if not isinstance(item, dict):
        raise InvalidEncoding("invalid version object")
    channel = item.get("channel")
    kind = item.get("kind")
    if not isinstance(channel, str):
        raise InvalidEncoding("invalid version channel")
    match kind:
        case "int":
            value = item.get("integer")
            if isinstance(value, int) and not isinstance(value, bool):
                return ChannelVersion(channel, value)
        case "float":
            value = item.get("number")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return ChannelVersion(channel, float(value))
        case "text":
            value = item.get("text")
            if isinstance(value, str):
                return ChannelVersion(channel, value)
        case _:
            pass
    raise InvalidEncoding("invalid version kind")


def encode_checkpoint(checkpoint: Checkpoint) -> str:
    """Checkpoint → JSON 文本。"""
    body: dict[str, Any] = {
        "v": checkpoint.format_version,
        "id": checkpoint.id,
        "ts": checkpoint.ts,
        "channel_values": [
            {"channel": item.channel, "tag": item.value.tag, "b64": encode_blob(item.value.data)}
            for item in checkpoint.channel_values
        ],
        "channel_versions": [_version_to_dto(item) for item in checkpoint.channel_versions],
        "versions_seen": [
            {"node": item.node, "versions": [_version_to_dto(version) for version in item.versions]}
            for item in checkpoint.versions_seen
        ],
        "updated_channels": None if checkpoint.updated_channels is None else list(checkpoint.updated_channels),
    }
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def decode_checkpoint(text: str) -> Checkpoint:
    """JSON 文本 → Checkpoint；畸形或类型不符抛 InvalidEncoding。"""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InvalidEncoding("invalid checkpoint json") from exc
    if not isinstance(data, dict):
        raise InvalidEncoding("checkpoint must be an object")
    raw_values = data.get("channel_values", [])
    if not isinstance(raw_values, list):
        raise InvalidEncoding("invalid channel_values")
    channel_values: list[ChannelValue] = []
    for item in raw_values:
        if not isinstance(item, dict):
            raise InvalidEncoding("invalid channel value")
        channel = item.get("channel")
        tag = item.get("tag")
        b64 = item.get("b64")
        if not isinstance(channel, str) or not isinstance(tag, str) or not isinstance(b64, str):
            raise InvalidEncoding("invalid channel value")
        channel_values.append(ChannelValue(channel, EncodedValue(tag, decode_blob(b64))))
    raw_versions = data.get("channel_versions", [])
    if not isinstance(raw_versions, list):
        raise InvalidEncoding("invalid channel_versions")
    channel_versions = tuple(_version_from_dto(item) for item in raw_versions)
    raw_seen = data.get("versions_seen", [])
    if not isinstance(raw_seen, list):
        raise InvalidEncoding("invalid versions_seen")
    seen: list[SeenVersions] = []
    for item in raw_seen:
        if not isinstance(item, dict) or not isinstance(item.get("node"), str):
            raise InvalidEncoding("invalid versions_seen")
        raw_for_node = item.get("versions", [])
        if not isinstance(raw_for_node, list):
            raise InvalidEncoding("invalid versions_seen")
        seen.append(SeenVersions(item["node"], tuple(_version_from_dto(version) for version in raw_for_node)))
    raw_updated = data.get("updated_channels")
    updated: tuple[str, ...] | None = None
    if isinstance(raw_updated, list) and all(isinstance(name, str) for name in raw_updated):
        updated = tuple(raw_updated)
    elif raw_updated is not None:
        raise InvalidEncoding("invalid updated_channels")
    format_version = data.get("v", 2)
    checkpoint_id = data.get("id", "")
    ts = data.get("ts", "")
    if not isinstance(format_version, int) or isinstance(format_version, bool):
        raise InvalidEncoding("invalid format version")
    if not isinstance(checkpoint_id, str) or not isinstance(ts, str):
        raise InvalidEncoding("invalid checkpoint fields")
    return Checkpoint(
        format_version=format_version,
        id=checkpoint_id,
        ts=ts,
        channel_values=tuple(channel_values),
        channel_versions=channel_versions,
        versions_seen=tuple(seen),
        updated_channels=updated,
    )


def encode_metadata(metadata: Metadata) -> str:
    """Metadata → JSON 文本。"""
    body: dict[str, Any] = {
        "source": metadata.origin.text(),
        "step": metadata.step,
        "parents": [{"ns": item.namespace, "id": item.checkpoint_id} for item in metadata.parents],
        "run_id": metadata.run_id,
    }
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def decode_metadata(text: str) -> Metadata:
    """JSON 文本 → Metadata；来源未知或畸形抛 InvalidEncoding。"""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InvalidEncoding("invalid metadata json") from exc
    if not isinstance(data, dict):
        raise InvalidEncoding("metadata must be an object")
    raw_source = data.get("source", "loop")
    origin = Origin.parse(raw_source) if isinstance(raw_source, str) else None
    if origin is None:
        raise InvalidEncoding("invalid metadata source")
    raw_step = data.get("step", 0)
    if not isinstance(raw_step, int) or isinstance(raw_step, bool):
        raise InvalidEncoding("invalid metadata step")
    raw_parents = data.get("parents", [])
    if not isinstance(raw_parents, list):
        raise InvalidEncoding("invalid metadata parents")
    parents: list[Parent] = []
    for item in raw_parents:
        if not isinstance(item, dict) or not isinstance(item.get("ns"), str) or not isinstance(item.get("id"), str):
            raise InvalidEncoding("invalid metadata parent")
        parents.append(Parent(item["ns"], item["id"]))
    raw_run_id = data.get("run_id")
    if raw_run_id is not None and not isinstance(raw_run_id, str):
        raise InvalidEncoding("invalid metadata run_id")
    return Metadata(origin=origin, step=raw_step, parents=tuple(parents), run_id=raw_run_id)
