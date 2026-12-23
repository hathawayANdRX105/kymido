"""包布局与代码风格约束：顶层模块才能有 `__init__.py`（mobile 例外）、`__init__.py` 只做 re-export、match 至少三个 case。"""

from __future__ import annotations

import ast
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2] / "src"

# mobile 是 `python -m mobile.main` 的入口，按 namespace package 运行，不需要 `__init__.py`。
NAMESPACE_MODULES = frozenset({"mobile"})


def _source_files() -> list[Path]:
    """src/ 下除 .deps 外的全部 Python 源文件。"""
    return sorted(path for path in SRC_ROOT.rglob("*.py") if ".deps" not in path.parts)


def _init_files() -> list[Path]:
    """src/ 下除 .deps 外的全部 `__init__.py`。"""
    return sorted(path for path in SRC_ROOT.rglob("__init__.py") if ".deps" not in path.parts)


def test_only_top_level_modules_have_one_init() -> None:
    """每个顶层模块目录有且只有一个 `__init__.py`（mobile 为 namespace package）；模块内部的子目录不得再出现 `__init__.py`。"""
    inits = _init_files()
    assert inits, "expected at least the top-level module __init__.py files"
    nested = [str(path.relative_to(SRC_ROOT)) for path in inits if path.parent.parent != SRC_ROOT]
    assert nested == []
    module_dirs = sorted(
        path.name
        for path in SRC_ROOT.iterdir()
        if path.is_dir() and not path.name.startswith(".") and path.name not in NAMESPACE_MODULES
    )
    assert sorted(path.parent.name for path in inits) == module_dirs
    assert not (SRC_ROOT / "mobile" / "__init__.py").exists()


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
            bad.append(f"{path.relative_to(SRC_ROOT)}:{node.lineno} {type(node).__name__}")
    assert bad == []


def test_no_all_exports() -> None:
    """所有源码都不再声明 `__all__`（由 `__init__.py` 的 import 决定导出名）。"""
    found: list[str] = []
    for path in _source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            targets: list[ast.expr] = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
            if any(isinstance(target, ast.Name) and target.id == "__all__" for target in targets):
                found.append(str(path.relative_to(SRC_ROOT)))
    assert found == []


def test_match_statements_have_at_least_three_cases() -> None:
    """`match` 只用于三个及以上 case；少于三个 case 的条件必须用 if。"""
    found: list[str] = []
    for path in _source_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Match) and len(node.cases) < 3:
                found.append(f"{path.relative_to(SRC_ROOT)}:{node.lineno} ({len(node.cases)} cases)")
    assert found == []
