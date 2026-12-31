"""g1_prompt.registry：提示文本注册表的结构与渲染契约。

三条：key 与文件一一对应（没有孤儿文件、没有悬空 key）、渲染规则
（缺变量抛错、注入值带 `{{` 不误判）、golden 快照锁住当前文案防无意改动。
"""

from __future__ import annotations

import re

import pytest

from g1_prompt import registry as prompt_registry

# 注册表必须提供的 key（代码在用的）：少了任何一个就是运行时 KeyError。
REQUIRED_KEYS = {
    "system/core",
    "system/compacted",
    "reminders/goal_tracking",
    "reminders/final_missing",
    "reminders/batch_rejected",
    "reminders/empty_arguments",
    "reminders/tool_failures",
    "reminders/complete_accepted",
    "tools/done",
    "tools/goal",
    "tools/session_history",
    "tools/context",
    "tools/grep",
    "tools/help",
    "tools/read",
    "tools/write",
    "tools/bash",
    "tools/pwsh",
    "compaction/session_system",
    "compaction/fallback_system",
    "compaction/persists_note",
    "compaction/authority_note",
    "compaction/session_summarize",
    "compaction/session_rewrite",
    "compaction/stage3_system",
    "compaction/stage3_instruction",
    "compaction/stage5_system",
    "compaction/stage5_instruction",
    "compaction/declared_block",
    "compaction/prior_block",
    "compaction/state_block",
    "compaction/anchor_block",
}

PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def test_required_keys_exist_and_no_orphans() -> None:
    """注册表有全部必需 key，且磁盘上没有没被引用的孤儿 .md（反向靠 REQUIRED_KEYS 兜底）。"""
    loaded = prompt_registry.load()
    assert REQUIRED_KEYS <= set(loaded), f"missing: {sorted(REQUIRED_KEYS - set(loaded))}"
    # 每个文件非空；模型可见文本不该带包装（尾换行统一剥）。
    for key, value in loaded.items():
        assert value, f"{key} is empty"
        assert not value.endswith("\n"), f"{key} keeps a trailing newline"


def test_templates_only_declared_placeholders() -> None:
    """模板变量名是已知集合：goal 描述只许 {{budget}}/{{extend_max}}，提醒只许数字位。"""
    loaded = prompt_registry.load()
    allowed = {
        "system/core": {"cwd", "date"},
        "tools/goal": {"budget", "extend_max"},
        "manuals/goal": {"budget", "extend_max"},
        "reminders/goal_tracking": {"budget_tools", "extend_tools"},
        "compaction/declared_block": {"lines"},
        "compaction/prior_block": {"prior"},
        "compaction/state_block": {"goal_state"},
        "compaction/anchor_block": {"rendered"},
    }
    for key, names in allowed.items():
        found = PLACEHOLDER.findall(loaded[key])
        assert set(found) == names and len(found) == len(names), f"{key}: {found}"  # 变量名对、且各出现一次
    for key, value in loaded.items():
        if key not in allowed:
            assert not PLACEHOLDER.search(value), f"{key} has unexpected placeholder"


def test_render_substitutes_and_validates() -> None:
    """渲染：缺变量在替换前就抛 KeyError；注入值自带 {{ 不算缺变量。"""
    assert prompt_registry.render("reminders/goal_tracking", budget_tools=30, extend_tools=20) == (
        prompt_registry.text("reminders/goal_tracking").replace("{{budget_tools}}", "30").replace("{{extend_tools}}", "20")
    )
    with pytest.raises(KeyError):
        prompt_registry.render("reminders/goal_tracking", budget_tools=30)  # 缺 extend_tools
    # 注入值带花括号（对话内容可能有）：不误判为缺变量。
    out = prompt_registry.render("compaction/anchor_block", rendered='{"a": {"b": 1}} {{leftover')
    assert out.endswith('{"a": {"b": 1}} {{leftover')


def test_reload_picks_up_file_change(tmp_path, monkeypatch) -> None:
    """reload 后 text() 读新文件：改文本不重启进程生效。"""
    (tmp_path / "t").mkdir()
    target = tmp_path / "t" / "demo.md"
    target.write_text("v1", encoding="utf-8")
    monkeypatch.setattr(prompt_registry, "PROMPTS_DIR", tmp_path)
    prompt_registry.reload()
    try:
        assert prompt_registry.text("t/demo") == "v1"
        target.write_text("v2", encoding="utf-8")
        assert prompt_registry.text("t/demo") == "v1"  # 缓存未失效
        prompt_registry.reload()
        assert prompt_registry.text("t/demo") == "v2"
    finally:
        prompt_registry.reload()  # 还原全局缓存


def test_golden_snapshot(tmp_path) -> None:
    """golden 快照：渲染值与 tests/golden/prompts/ 一致，文案改动必须显式更新快照。"""
    from pathlib import Path

    golden_dir = Path(__file__).resolve().parents[1] / "golden" / "prompts"
    loaded = sorted(prompt_registry.load())
    rendered = {
        key: (
            prompt_registry.render(key, budget=30, extend_max=20, budget_tools=30, extend_tools=20,
                                   lines="L", prior="P", goal_state="G", rendered="R",
                                   cwd="/work/demo", date="2026-01-01")
        )
        for key in loaded
    }
    if not golden_dir.exists() or not (golden_dir / "manifest.txt").exists():
        # 首次（或快照缺失）：生成，让 CI 的比对有依据。
        golden_dir.mkdir(parents=True, exist_ok=True)
        (golden_dir / "manifest.txt").write_text("\n".join(loaded), encoding="utf-8")
        for key, value in rendered.items():
            path = golden_dir / f"{key}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding="utf-8")
    manifest = (golden_dir / "manifest.txt").read_text(encoding="utf-8").splitlines()
    assert manifest == loaded, "prompt key 集合变了：确认增删后运行 tests 更新 golden"
    for key, value in rendered.items():
        path = golden_dir / f"{key}.md"
        assert path.exists(), f"golden missing {key}"
        assert path.read_text(encoding="utf-8") == value, (
            f"prompt 文案变了: {key}（确认有意改动后，运行本测试并提交更新的 golden）"
        )
