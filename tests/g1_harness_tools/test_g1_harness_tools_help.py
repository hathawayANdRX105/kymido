"""help 工具与空值参数口径（省略 = 不传 key，空串等于没传）的测试。"""

from __future__ import annotations

import json

from g0_core.harness_types.tool_contract import Call, Env, Kind, Parameters, Property, Result, Risk
from g1_harness_tools.common.args import arg_string, drop_omitted_optional
from g1_harness_tools.help import HELP_NAME, HelpTool
from g2_harness_runtime.middleware.contract import CallContext
from g2_harness_runtime.tool_dispatch import clean_arguments, dispatch
from g1_prompt import registry as prompt_registry


class _StubTool:
    """最小工具桩：一个参数（可省）的 probe 工具。"""

    def __init__(self, name: str, desc: str) -> None:
        self.name = name
        self.description = desc
        self.risk = Risk.READ
        self.parameters = Parameters(
            properties=(Property("limit", Kind.INTEGER, "how many; omitted = all."),),
            required=(),
        )

    def invoke(self, call: Call, env: Env) -> Result:
        """总是成功：返回参数原文，方便断言清理后的参数。"""
        return Result(call.id, f"args={call.arguments}", failed=False)


def _help(args: str = '{"action":"list"}') -> Result:
    """调用 help（带两个工具绑上去）。"""
    tool = HelpTool(prompts=prompt_registry)
    tool.bind((_StubTool("alpha", "First tool does alpha things. More detail here."), _StubTool("beta", "Beta is second.")))
    return tool.invoke(Call(id="h", name=HELP_NAME, arguments=args), Env("."))


def test_help_list_and_query() -> None:
    """action=list 列全部工具的一句话说明；action=query 给完整描述 + 参数表；未知工具报错。"""
    overview = _help()
    assert overview.failed is False
    assert "2 tools:" in overview.output
    assert "- alpha: First tool does alpha things." in overview.output
    assert "- beta: Beta is second." in overview.output
    full = _help('{"action":"query","tool":"alpha"}')
    assert full.failed is False
    assert "First tool does alpha things. More detail here." in full.output
    assert "limit (integer, optional)" in full.output
    bad = _help('{"action":"query","tool":"nope"}')
    assert bad.failed and "unknown tool" in bad.output and "alpha, beta" in bad.output
    # query 缺 tool、未知 action 都报错。
    assert _help('{"action":"query"}').failed
    assert _help('{"action":"nope"}').failed


def test_help_accepts_blank_arguments_as_empty_object() -> None:
    """arguments 传空串 "" 也当 {}：action 缺省按 list 处理（空 = 没传，不是解析失败）。"""
    assert _help("").failed is False
    assert "alpha" in _help("").output


def test_empty_string_optional_args_are_dropped_before_validation() -> None:
    """可选参数传空串（""/空白/null）按没传处理：clip 后 schema 校验通过；必填不受影响。"""
    tool = _StubTool("alpha", "x")
    cleaned = json.loads(clean_arguments(tool, '{"limit":"","action":"x"}'))
    assert "limit" not in cleaned and cleaned == {"action": "x"}
    # 必填参数传空串不会被删（留给校验/工具报错）。
    class _RequiredTool:
        parameters = Parameters(
            properties=(Property("title", Kind.STRING, "required."), Property("brief", Kind.STRING, "optional.")),
            required=("title",),
        )

    assert drop_omitted_optional(_RequiredTool(), {"title": "", "brief": ""}) == {"title": ""}
    # dispatch 路径：limit="" → 走默认（不报 "limit must be integer"）。
    ctx = CallContext(session_id=1, turn_id=1, round=1, internal=False, call_index=0)
    result = dispatch(Call(id="c", name="alpha", arguments='{"limit":""}'), (tool,), ctx, Env("."))
    assert result.failed is False and result.output == "args={}"


def test_arg_string_treats_blank_as_missing() -> None:
    """arg_string：空串/纯空白与缺失一样返回 None（兜底，直接 invoke 也安全）。"""
    assert arg_string({}, "section") is None
    assert arg_string({"section": ""}, "section") is None
    assert arg_string({"section": "   "}, "section") is None
    assert arg_string({"section": "completed"}, "section") == "completed"


def test_help_action_is_optional_and_omitted_means_list() -> None:
    """help 的 action 可省（schema 不 required）；省略按 list 处理，dispatch 校验也不拒。"""
    from g2_harness_runtime.tool_dispatch import validate_arguments

    tool = HelpTool(prompts=prompt_registry)
    assert tool.parameters.required == ()
    assert validate_arguments(tool, "{}") is None
    assert validate_arguments(tool, "") is None
    result = tool.invoke(Call(id="h", name=HELP_NAME, arguments="{}"), Env("."))
    assert result.failed is False


def test_focus_guard_allows_help_when_budget_exhausted() -> None:
    """超预算时 FocusGuard 仍放行 goal 与 help（模型要能切焦点/查用法自救）。"""
    from g2_harness_runtime.middleware.contract import CallContext
    from g2_harness_runtime.middleware.focus_guard import FocusGuard

    guard = FocusGuard(lambda: "focus budget exhausted")
    ctx = CallContext(session_id=1, turn_id=1, round=1, internal=False, call_index=0)
    for name in ("goal", "help"):
        assert guard.run(Call(id="c", name=name, arguments="{}"), ctx) is not None
        assert not isinstance(guard.run(Call(id="c", name=name, arguments="{}"), ctx), type(guard.run(Call(id="x", name="read", arguments="{}"), ctx)))
