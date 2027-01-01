"""工具契约：所有工具（内置、MCP、子代理）适配的唯一接口。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class Risk(Enum):
    """工具风险级别：read 只读，write 可写。"""
    READ = "read"
    WRITE = "write"


class Kind(Enum):
    """工具参数类型：string / integer / number / boolean / array / object。"""
    STRING = "string"
    INTEGER = "integer"
    NUMBER = "number"
    BOOLEAN = "boolean"
    ARRAY = "array"
    OBJECT = "object"

    def json_name(self) -> str:
        """Schema 里的类型名。"""
        return self.value


@dataclass(frozen=True, slots=True)
class Property:
    """工具参数的一个属性：名称、类型与说明。

    `items` 仅对 array 有意义（元素类型）；`enum_values` 非空时限定 string 的允许值。
    """
    name: str
    kind: Kind
    description: str
    items: Kind | None = None
    enum_values: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Parameters:
    """工具的 JSON Schema 参数声明（属性与必需字段）。"""
    properties: tuple[Property, ...] = ()
    required: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Call:
    """模型发起的一次工具调用：id、名称与 JSON 参数文本。"""
    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class Result:
    """工具调用的结果：对应 call_id、输出文本与是否失败。"""
    call_id: str
    output: str
    failed: bool = False


@dataclass(frozen=True, slots=True)
class Env:
    """工具执行环境：会话工作目录。"""
    cwd: str


class ToolError(Exception):
    """工具失败：只有失败，不区分原因（调用方把消息写回给模型）。"""


class Tool(Protocol):
    """工具契约：名称、说明、风险、参数与 invoke。

    `description` 是只读属性（协议只要求读）：描述统一来自提示注册表，
    工具可以用 property 按次取，也可以在 __init__ 里赋实例属性。
    """

    name: str
    risk: Risk
    parameters: Parameters

    @property
    def description(self) -> str:
        """工具描述文本（读给模型的用法说明）。"""
        ...

    def invoke(self, call: Call, env: Env) -> Result:
        """执行一次工具调用；失败抛 ToolError 或返回 failed 结果。"""
        ...
