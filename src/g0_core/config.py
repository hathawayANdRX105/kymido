"""config —— 运行时设置。

单一注册表、单一优先级：env（非空）> 代码默认值（数据库行在业务层合并）。
每次读取都带来源，便于分辨「有意修改」与「从未配置」。

层规则：config -> core。绝不导入业务包或 dto。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from os import environ as _environ


class Source(Enum):
    """配置值的来源：环境变量、数据库行或代码默认值。"""
    ENV = "env"
    DATABASE = "database"
    FALLBACK = "fallback"


class Command(Enum):
    """进程子命令：serve / routes / probe。"""
    SERVE = "serve"
    ROUTES = "routes"
    PROBE = "probe"


@dataclass(frozen=True, slots=True)
class Spec:
    """一个注册键：名称、env 覆盖、代码默认值。"""

    key: str
    env: str
    fallback: str


ConfigSet = tuple[Spec, ...]


@dataclass(slots=True)
class Config:
    """已加载的配置表：按注册键存值与来源。"""
    args: tuple[str, ...]
    values: dict[str, str] = field(default_factory=dict)
    sources: dict[str, Source] = field(default_factory=dict)

    @classmethod
    def load(cls, args: list[str] | tuple[str, ...], sets: tuple[ConfigSet, ...], env: dict[str, str] | None = None) -> Config:
        """加载若干配置组。空字符串视为未设置，回落到默认值。"""
        source_env = _environ if env is None else env
        values: dict[str, str] = {}
        sources: dict[str, Source] = {}
        for spec in (spec for group in sets for spec in group):
            from_env = source_env.get(spec.env)
            values[spec.key] = from_env if from_env else spec.fallback
            sources[spec.key] = Source.ENV if from_env else Source.FALLBACK
        return cls(tuple(args), values=values, sources=sources)

    def value(self, key: str) -> str | None:
        """按键取值；未注册的键返回 None。"""
        return self.values.get(key)

    def source(self, key: str) -> Source | None:
        """按键取来源；未注册的键返回 None。"""
        return self.sources.get(key)

    def command(self) -> Command:
        """把命令行参数解析成 Command，未知名称回落到 serve。"""
        name = self.command_name()
        if name == "routes":
            return Command.ROUTES
        if name == "probe":
            return Command.PROBE
        return Command.SERVE

    def command_name(self) -> str:
        """命令行里的子命令名；没有时是 serve。"""
        return "serve" if len(self.args) < 2 else self.args[1]


def load_all(args: tuple[str, ...], sets: tuple[ConfigSet, ...], env: dict[str, str] | None = None) -> Config:
    """一次加载多组配置；空组允许。"""
    return Config.load(args, sets, env=env)
