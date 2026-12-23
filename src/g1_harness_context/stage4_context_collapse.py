"""Stage 4: ContextCollapse（>90%）——文件读取折叠成清单（零模型）。

扫描可见历史里的 read 调用与结果，按路径去重，生成一份「文件清单 +
关键摘录」检查点；确定性输出（同输入同文本），方便测试与 diff。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from g0_core.harness_types.record import Record, Summary, ToolCallPart, ToolResultPart

from . import stage0_checkpoint as checkpoint

# 每文件摘录的字符上限。
EXCERPT_CHARS = 2_000


@dataclass(slots=True)
class _FileEntry:
    path: str
    bytes: int
    excerpt: str


def _excerpt_of(output: str) -> str:
    raw = output.encode("utf-8")
    if len(raw) <= EXCERPT_CHARS:
        return output
    end = EXCERPT_CHARS
    while end < len(raw) and (raw[end] & 0xC0) == 0x80:
        end += 1
    return raw[:end].decode("utf-8")


def _collect_files(history: Sequence[Record], from_index: int, to_index: int) -> list[_FileEntry]:
    """按首次出现顺序收集 read 过的文件；重复读取只更新字节数、摘录取第一次。"""
    calls: dict[str, str] = {}
    by_path: dict[str, _FileEntry] = {}
    for record in history[from_index:to_index]:
        match record.part:
            case ToolCallPart(call) if call.name == "read":
                path = checkpoint.read_path(call.arguments)
                if path is not None:
                    calls[call.id] = path
            case ToolResultPart(result):
                path = calls.get(result.call_id)
                if path is None:
                    continue
                size = len(result.output.encode("utf-8"))
                entry = by_path.get(path)
                if entry is not None:
                    entry.bytes = size  # 重读只更新大小
                else:
                    by_path[path] = _FileEntry(path, size, _excerpt_of(result.output))
            case _:
                continue
    return list(by_path.values())


def collapse(history: Sequence[Record]) -> Summary | None:
    """对可见历史做文件清单折叠；没有 read 记录返回 None。

    零模型、确定性：条目按首次出现排序；`until` 是折叠时最后一条可见记录的 id。
    只收 `read`（文件清单的目的就是路径+摘录）；`failed == True` 的结果也算，
    因为「读失败」本身是恢复工作所需的事实。
    """
    from_index = checkpoint.visible_start(history)
    to_index = len(history)
    if from_index >= to_index:
        return None
    entries = _collect_files(history, from_index, to_index)
    if not entries:
        return None

    out: list[str] = []
    previous = checkpoint.last_summary(history)
    if previous is not None:
        out.append(f"[previous summary]\n{previous.text}\n\n")
    dialogue = checkpoint.render_dialogue(history, from_index, to_index)
    if dialogue:
        out.append(f"Conversation (collapsed):\n{dialogue}\n")
    out.append("File inventory (older history collapsed):\n")
    out.extend(f"- {entry.path} ({entry.bytes} bytes):\n{entry.excerpt}\n" for entry in entries)
    return Summary(until=history[to_index - 1].id, text="".join(out))
