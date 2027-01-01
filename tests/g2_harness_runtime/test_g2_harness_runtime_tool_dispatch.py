"""g2_harness_runtime.tool_dispatch：参数校验与工具调用调度。"""

from __future__ import annotations

from g0_core.harness_types.record import Observer, Part, ToolResultPart
from g0_core.harness_types.tool_contract import (
    Call,
    Env,
    Kind,
    Parameters,
    Property,
    Result,
    Risk,
)
from g2_harness_runtime.tool_dispatch import dispatch_tool_call, validate_arguments
from g1_prompt import registry as prompt_registry


def _env() -> Env:
    return Env(".")


def test_validate_arguments_reports_missing_wrong_type_and_bad_json() -> None:
    """validate_arguments：缺必需字段、类型不对、非对象、非 JSON 都返回说明。"""

    class Tool:
        name = "read"
        description = ""
        risk = Risk.READ
        parameters = Parameters(
            properties=(
                Property("path", Kind.STRING, "file path"),
                Property("limit", Kind.INTEGER, "max lines"),
            ),
            required=("path",),
        )

    assert validate_arguments(Tool(), '{"path":"a.txt"}') is None
    assert validate_arguments(Tool(), "{}") == 'invalid arguments: missing "path"'
    assert validate_arguments(Tool(), '{"path":42}') == 'invalid arguments: "path" must be string'
    assert validate_arguments(Tool(), "[1]") == "invalid arguments: must be a JSON object"
    assert validate_arguments(Tool(), "nope") == "invalid arguments: not valid JSON"


def test_validate_arguments_array_number_object_enum() -> None:
    """number / array 元素类型 / object / string enum 都参与校验。"""

    class Tool:
        name = "search"
        description = ""
        risk = Risk.READ
        parameters = Parameters(
            properties=(
                Property("tags", Kind.ARRAY, "", items=Kind.STRING),
                Property("scores", Kind.ARRAY, "", items=Kind.NUMBER),
                Property("mode", Kind.STRING, "", enum_values=("fast", "safe")),
                Property("meta", Kind.OBJECT, ""),
                Property("ratio", Kind.NUMBER, ""),
            ),
            required=("tags", "scores", "mode", "meta", "ratio"),
        )

    ok = '{"tags":["a","b"],"scores":[1,2.5],"mode":"fast","meta":{},"ratio":0.5}'
    assert validate_arguments(Tool(), ok) is None
    assert validate_arguments(Tool(), '{"tags":[1],"scores":[],"mode":"fast","meta":{},"ratio":1}') == 'invalid arguments: "tags" must be array'
    assert validate_arguments(Tool(), '{"tags":[],"scores":[],"mode":"slow","meta":{},"ratio":1}') == 'invalid arguments: "mode" must be string'
    assert validate_arguments(Tool(), '{"tags":[],"scores":[],"mode":"fast","meta":{},"ratio":"x"}') == 'invalid arguments: "ratio" must be number'
    assert validate_arguments(Tool(), '{"tags":[],"scores":[],"mode":"fast","meta":[],"ratio":1}') == 'invalid arguments: "meta" must be object'


def test_dispatch_tool_call_rejects_invalid_arguments_without_invoking_tool() -> None:
    """参数不合法时回给模型一条 failed 结果，不执行工具。"""

    class ReadTool:
        name = "read"
        description = ""
        risk = Risk.READ
        parameters = Parameters(
            properties=(Property("path", Kind.STRING, ""),),
            required=("path",),
        )

        def __init__(self) -> None:
            self.called = 0

        def invoke(self, call: Call, env: Env) -> Result:
            self.called += 1
            return Result(call.id, "ok", False)

    tool = ReadTool()
    records: list[Part] = []
    dispatch_tool_call([tool], 1, Call("c1", "read", "{}"), Observer(), _env(), lambda turn_id, part: records.append(part))
    assert tool.called == 0
    result = records[-1]
    assert isinstance(result, ToolResultPart)
    assert result.result.failed
    assert result.result.output == 'invalid arguments: missing "path"'


def test_dispatch_tool_call_honours_env_cwd() -> None:
    """dispatch 把 env.cwd 原样交给工具。"""

    class Capture:
        name = "bash"
        description = ""
        risk = Risk.WRITE
        parameters = Parameters()
        seen = ""

        def invoke(self, call: Call, env: Env) -> Result:
            Capture.seen = env.cwd
            return Result(call.id, "ok", False)

    records: list[Part] = []
    dispatch_tool_call([Capture()], 1, Call("c1", "bash", "{}"), Observer(), Env("/tmp/project"), lambda turn_id, part: records.append(part))
    assert Capture.seen == "/tmp/project"
    assert len(records) == 1
