"""工作区目录浏览：嵌入 Host 与 ACP 共用，列出的路径必须落在 home 目录内。"""

from __future__ import annotations

import os
from dataclasses import dataclass


class InvalidPath(Exception):
    """路径不是绝对路径或越出了 home 目录。"""


@dataclass(frozen=True, slots=True)
class Entry:
    """目录列表的一项：名称、绝对路径与是否含子目录。"""
    name: str
    path: str
    has_children: bool


@dataclass(frozen=True, slots=True)
class Listing:
    """目录浏览结果：home 根、当前路径与子目录列表。"""
    home: str
    path: str
    dirs: tuple[Entry, ...]


def _within(path: str, root: str) -> bool:
    if path == root:
        return True
    if root == os.sep:
        return path.startswith(os.sep)
    return path.startswith(root) and len(path) > len(root) and path[len(root)] == os.sep


def _has_children(path: str) -> bool:
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    return True
    except OSError:
        return False
    return False


def list_directories(home: str, requested: str | None = None) -> Listing:
    """列出 home 下的子目录（跳过隐藏目录），按名称忽略大小写排序。

    `requested` 为空或是 home 本身时列 home；否则必须落在 home 内。
    """
    target = home if not requested else requested
    if not os.path.isabs(target):
        raise InvalidPath(target)
    root = os.path.realpath(home) if os.path.exists(home) else os.path.normpath(home)
    path = os.path.realpath(target) if os.path.exists(target) else os.path.normpath(target)
    if not _within(path, root):
        raise InvalidPath(target)
    entries: list[Entry] = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_dir():
                        continue
                except OSError:
                    continue
                full = os.path.join(path, entry.name)
                entries.append(Entry(entry.name, full, _has_children(full)))
    except FileNotFoundError:
        raise
    except OSError:
        pass
    entries.sort(key=lambda item: item.name.lower())
    return Listing(root, path, tuple(entries))
