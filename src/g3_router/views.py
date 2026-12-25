"""原生 Harness 记录的 HTTP 视图投影：领域状态留在 Host 内。

- `sessions` 投影会话列表（含 git root 与运行态）；
- `history` 把 Record 列表投影成 UI 历史消息（summary 检查点不进 UI）；
- `directories` 投影目录浏览结果（camelCase `hasChildren`）。
"""

from __future__ import annotations

import json
import os
from typing import Any

from g0_core.harness_types.record import (
    Assistant,
    Final,
    Input,
    Reasoning,
    Summary,
    ToolCallPart,
    ToolResultPart,
    TurnEnd,
)
from g1_harness_storage import SessionSummary, WorkspaceInfo
from g2_harness_runtime import Runtime as Host
from g2_harness_runtime.workspace import Listing

from .event import preview_arg, stop_error, stop_wire, tool_kind

# history 只带简略预览：思考条目取首行前 TEXT_PREVIEW_CHARS 字符，
# 工具输入/输出取前几行；展开查看某条时再走 entry_detail 取全文。
# assistant 正文不截断：无 final 的消息（stopped / final_missing / error）靠它展示与复制。
TEXT_PREVIEW_CHARS = 200
TOOL_INPUT_PREVIEW_LINES = 7
TOOL_OUTPUT_PREVIEW_LINES = 7


def _estimate_tokens(text: str) -> int:
    """与前端 token_estimate.ts 同口径的 token 估算：CJK 逐字，其余约 4:1。

    两侧测试共用同一张样例表 ui/kit/chat-message/parity_samples.json。
    """
    cjk = 0
    other = 0
    for char in text.strip():
        code = ord(char)
        if 0x3400 <= code <= 0x9FFF or 0xF900 <= code <= 0xFAFF:
            cjk += 1
        else:
            other += 1
    return cjk + (other + 3) // 4


def _text_fields(text: str) -> dict[str, Any]:
    """思考条目的简略投影：首行预览 + 全文统计。"""
    lines = text.splitlines()
    first = lines[0] if lines else ""
    preview = first[:TEXT_PREVIEW_CHARS]
    return {
        "text": preview,
        "preview": preview != text,
        "textChars": len(text),
        "textLines": len(lines),
        "textTokens": _estimate_tokens(text),
    }


def _tool_input_text(arguments: str) -> str:
    """工具参数 JSON → `key: value` 逐行文本（与前端 toolInputText 同构；非对象原样返回）。

    两侧测试共用同一张样例表 ui/kit/chat-message/parity_samples.json。
    """
    text = arguments.strip()
    if not text.startswith("{"):
        return text
    try:
        record = json.loads(text)
    except ValueError:
        return text
    if not isinstance(record, dict):
        return text
    if not record:
        return ""
    rows: list[str] = []
    for key, value in record.items():
        shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        rows.append(f"{key}: {shown}")
    return "\n".join(rows)


def _clip_lines(text: str, limit: int) -> tuple[str, int]:
    """取前 limit 行作预览，并返回全文总行数。"""
    lines = text.splitlines()
    if len(lines) <= limit:
        return text, len(lines)
    return "\n".join(lines[:limit]), len(lines)


def git_root(cwd: str) -> str | None:
    """从工作目录向上查找 git 仓库根；普通仓库是 .git 目录所在目录。

    worktree / 子模块的 .git 是文件，按其中的 `gitdir:` 归到主仓库；找不到返回 None。
    """
    current = cwd
    while current:
        marker = os.path.join(current, ".git")
        if os.path.exists(marker):
            if os.path.isfile(marker):
                try:
                    with open(marker, "r", encoding="utf-8", errors="replace") as handle:
                        root = _gitdir_root(handle.read(4096))
                except OSError:
                    root = None
                if root:
                    return root
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None


def _gitdir_root(content: str) -> str | None:
    """解析 `.git` 文件里的 `gitdir: <路径>`，取 `.git` 之前的部分作为主仓库根。"""
    line = content.strip()
    if not line.startswith("gitdir:"):
        return None
    gitdir = line[len("gitdir:") :].strip()
    end = len(gitdir)
    while True:
        index = gitdir.rfind("/.git", 0, end)
        if index == -1:
            return None
        rest = gitdir[index + len("/.git") :]
        if rest == "" or rest.startswith("/"):
            return None if index == 0 else gitdir[:index]
        end = index


def session_row(host: Host, record: SessionSummary) -> dict[str, Any]:
    """把一条会话摘要投影成前端 `WireSession` 形状（status 区分 running/archived）。"""
    if record.archived:
        status = "archived"
    elif host.is_running(record.id):
        status = "running"
    else:
        status = record.last_stop or "idle"
    return {
        "sessionId": str(record.id),
        "cwd": record.cwd,
        "repoRoot": git_root(record.cwd),
        "title": record.title,
        "archived": record.archived,
        "pinned": record.pinned_at is not None,
        "status": status,
        "lastStop": record.last_stop,
        "lastActiveAt": record.last_active_at,
        "workspaceId": None if record.workspace_id is None else str(record.workspace_id),
    }


def sessions(host: Host) -> list[dict[str, Any]]:
    """会话列表投影（顺序沿用 Host 的置顶优先 + 最近活跃倒序）。"""
    return [session_row(host, record) for record in host.list_sessions()]


def workspace_row(record: WorkspaceInfo) -> dict[str, str]:
    """把一条工作区记录投影成前端 `HarnessWorkspaceRow`。"""
    return {"workspaceId": str(record.id), "path": record.path, "title": record.title}


def workspaces(host: Host) -> list[dict[str, str]]:
    """工作区列表投影。"""
    return [workspace_row(record) for record in host.list_workspaces()]


def _version_view(host: Host, session_id: int, record: Any) -> dict[str, Any] | None:
    """用户消息在分支点上的版本：同父同 kind 的兄弟列表。"""
    version = host.version_of(session_id, record.id, "input", record.parent_id)
    if version is None:
        return None
    return {"index": version.index, "count": version.count, "prevSeq": version.prev, "nextSeq": version.next}


def _history_message(host: Host, session_id: int, record: Any, turn_started_at: int | None) -> dict[str, Any] | None:
    """把一条 Record 投影成历史消息；summary 检查点不进 UI（返回 None）。"""
    base = {"seq": record.id, "turnId": record.turn_id, "text": ""}
    match record.part:
        case Input(text):
            return {
                **base,
                "parentSeq": record.parent_id,
                "kind": "input",
                "text": text,
                "version": _version_view(host, session_id, record),
            }
        case Assistant(text):
            return {**base, "kind": "assistant", "text": text}
        case Final(text):
            return {**base, "kind": "final", "text": text}
        case Reasoning(text):
            return {**base, "kind": "reasoning", **_text_fields(text)}
        case ToolCallPart(call):
            full = _tool_input_text(call.arguments)
            preview, lines = _clip_lines(full, TOOL_INPUT_PREVIEW_LINES)
            return {
                **base,
                "kind": "tool_call",
                "toolCallId": call.id,
                "toolName": call.name,
                "toolKind": tool_kind(call.name, call.arguments),
                "toolTitle": f"{call.name} {preview_arg(call.arguments)}",
                "toolInput": preview,
                "toolInputLines": lines,
                "toolInputChars": len(full),
            }
        case ToolResultPart(result):
            preview, lines = _clip_lines(result.output, TOOL_OUTPUT_PREVIEW_LINES)
            return {
                **base,
                "kind": "tool_result",
                "toolCallId": result.call_id,
                "toolOutput": preview,
                "toolOutputLines": lines,
                "toolOutputChars": len(result.output),
                "toolFailed": result.failed,
            }
        case TurnEnd(reason):
            elapsed = None
            if turn_started_at is not None and record.created_at >= turn_started_at and record.created_at > 0:
                elapsed = record.created_at - turn_started_at
            return {
                **base,
                "kind": "turn_end",
                "stopReason": stop_wire(reason),
                "error": stop_error(reason),
                "elapsedMs": elapsed,
            }
        case Summary():
            return None
    raise AssertionError("unreachable")


def history(host: Host, session_id: int) -> list[dict[str, Any]]:
    """历史投影：summary 不进 UI；turn_end 携带 turnId/stopReason/error/elapsedMs。"""
    host.is_archived(session_id)  # 会话不存在时抛 SessionNotFound
    messages: list[dict[str, Any]] = []
    current_turn: int | None = None
    turn_started_at: int | None = None
    for record in host.load_history(session_id):
        if current_turn is None or record.turn_id != current_turn:
            current_turn = record.turn_id
            turn_started_at = record.created_at if record.created_at > 0 else None
        message = _history_message(host, session_id, record, turn_started_at)
        if message is not None:
            messages.append(message)
    return messages


def entry_detail(host: Host, session_id: int, seq: int) -> dict[str, Any] | None:
    """按条目 seq 取全文：history 只带预览，展开查看某条时来取具体内容。

    tool_call 条目一并带出配对 tool_result 的完整输出（前端一次请求填输入+输出）。
    """
    host.is_archived(session_id)  # 会话不存在时抛 SessionNotFound
    records = host.load_history(session_id)
    index = next((i for i, record in enumerate(records) if record.id == seq), None)
    if index is None:
        return None
    target = records[index]
    base: dict[str, Any] = {"seq": seq}
    part = target.part
    match part:
        case Input(text):
            return {**base, "kind": "input", "text": text}
        case Assistant(text):
            return {**base, "kind": "assistant", "text": text}
        case Final(text):
            return {**base, "kind": "final", "text": text}
        case Reasoning(text):
            return {**base, "kind": "reasoning", "text": text}
        case ToolCallPart(call):
            detail: dict[str, Any] = {**base, "kind": "tool_call", "toolInput": _tool_input_text(call.arguments)}
            # call id 不保证全会话唯一（兼容网关常从 call_0 递增）：只往同一 turn 内
            # 目标记录之后找，第一份配对的 tool_result 才是这次调用的输出。
            for record in records[index + 1 :]:
                if record.turn_id != target.turn_id:
                    break
                other = record.part
                if isinstance(other, ToolResultPart) and other.result.call_id == call.id:
                    detail["toolOutput"] = other.result.output
                    break
            return detail
        case ToolResultPart(result):
            return {**base, "kind": "tool_result", "toolOutput": result.output}
        case _:
            return None


def directories(listing: Listing) -> dict[str, Any]:
    """目录浏览投影：camelCase `hasChildren`（前端 WireDirListing 契约）。"""
    return {
        "home": listing.home,
        "path": listing.path,
        "dirs": [{"name": entry.name, "path": entry.path, "hasChildren": entry.has_children} for entry in listing.dirs],
    }
