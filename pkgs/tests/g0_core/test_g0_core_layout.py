"""包布局约束：只有 g 层顶层包有 `__init__.py`，且只做 re-export。"""

from __future__ import annotations

import ast
from pathlib import Path

PKGS_ROOT = Path(__file__).resolve().parents[2]


def _source_files() -> list[Path]:
    """pkgs/ 下除 .deps 外的全部 Python 源文件。"""
    return sorted(path for path in PKGS_ROOT.rglob("*.py") if ".deps" not in path.parts)


def _init_files() -> list[Path]:
    """pkgs/ 下除 .deps 外的全部 `__init__.py`。"""
    return sorted(path for path in PKGS_ROOT.rglob("__init__.py") if ".deps" not in path.parts)


def test_only_top_level_layer_packages_have_init() -> None:
    """只允许 g0~g3 顶层包有 `__init__.py`；任何子目录都不得再嵌一个模块包。"""
    inits = _init_files()
    assert inits, "expected at least the g-layer __init__.py files"
    nested = [str(path.relative_to(PKGS_ROOT)) for path in inits if path.parent.parent != PKGS_ROOT]
    assert nested == []
    not_layer = [str(path.relative_to(PKGS_ROOT)) for path in inits if not path.parent.name.startswith(("g0_", "g1_", "g2_", "g3_"))]
    assert not_layer == []


def test_init_files_only_reexport() -> None:
    """每个 `__init__.py` 只能有模块 docstring 和 import 语句（纯 re-export，不得有代码）。"""
    bad: list[str] = []
    for path in _init_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for index, node in enumerate(tree.body):
            if index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            bad.append(f"{path.relative_to(PKGS_ROOT)}:{node.lineno} {type(node).__name__}")
    assert bad == []


def test_no_all_exports() -> None:
    """所有源码都不再声明 `__all__`（由 `__init__.py` 的 import 决定导出名）。"""
    found: list[str] = []
    for path in _source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            targets: list[ast.expr] = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
            if any(isinstance(target, ast.Name) and target.id == "__all__" for target in targets):
                found.append(str(path.relative_to(PKGS_ROOT)))
    assert found == []
