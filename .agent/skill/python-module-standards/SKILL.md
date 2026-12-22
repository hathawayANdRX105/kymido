---
name: python-module-standards
description: Python 模块管理与代码规范。用于编写、审查或重构本仓库 `pkgs/` 下的 Python 代码：包/模块布局、分层边界、命名、导入与 re-export、类型标注、控制流、错误、docstring、测试与工具链。
---

# Python Module & Code Standards

本 skill 把通用的 Python 工程规范落到本仓库的 `pkgs/` 布局上。任务是审查或新增 Python 模块时先按本清单检查，再改代码。

## 1. 模块与包布局（最高优先级）

- `pkgs/` 下**只有第一层子目录是模块**：`g0_core`、`g1_*`、`g2_*`、`g3_*`、`mobile`。
- 每个顶层模块目录**有且只有一个** `__init__.py`。
- **模块内部的子目录禁止出现 `__init__.py`**（如 `g1_harness_storage/checkpoint/`、`g1_model_request/protocol/`、`g1_harness_tools/read/`），它们是 namespace package，直接按完整路径导入。
- `__init__.py` 只能是模块 docstring + `import` / `from ... import ...`（纯 re-export）；禁止函数、类、常量赋值、`if`、以及 `__all__`。
- 模块按**职责**拆文件：一个文件只做一件事；禁止 `helper.py`、`utils.py`、`root.py`、`mod.py`、`index.py` 这类无领域含义的聚合/杂物文件。Zig 的 `root.zig` 聚合文件在 Python 里对应的是 `__init__.py` 或一个有领域名的模块（如 `g1_harness_context/compaction.py`）。
- 不允许两个同名文件承载不同职责（如旧的 `g1_model_request/messages.py` 与 `protocol/messages.py`）；命名必须能区分职责。
- 分层依赖：`g0_core` 不依赖上层；`g1_*` 只依赖 `g0_core`/同层 g1；`g2_*` 可依赖 `g0`/`g1`；`g3_*` 可依赖 `g0`~`g2`；`mobile` 是唯一装配与启动处。
- 通用基础词汇放到 `g0_core`（如 `g0_core/catalog_types.py`），不要让 g1 反向依赖 g2。
- 启动/装配与领域逻辑分开：`mobile/main.py` 只做配置 → 数据库 → 迁移 → 路由/鉴权 → aiohttp 应用；启动入口只有一个（`python -m mobile.main`），不得同时留 `main.py` + `__main__.py` 两个入口。

## 2. 命名

- 文件与目录：`snake_case`，名字说明领域职责（`routing_config.py`、`tool_dispatch.py`、`completion.py`、`checkpoint/store.py`）。
- 包/类：`PascalCase`；函数/变量：`snake_case`；模块级常量：`UPPER_SNAKE`。
- 函数是动词短语：`select_route`、`dispatch_tool_call`、`validate_arguments`；布尔值读起来是谓词：`is_running`、`has_visible_text`。
- 私有辅助函数必须在同文件里名字不重复、语义明确；不同模块的同名私有函数若含义不同，改成带领域前缀的名字（`_model_view` / `_channel_view` / `_preset_view`）。
- 测试辅助函数按语义命名：协程用 `run_async`，Agent 循环用 `run_turn`，不要到处都叫 `_run`。
- `__init__.py` 里的 re-export 不要遮蔽同名子模块（例如不要在 `mobile/__init__.py` 里导出名为 `main` 的函数，它会覆盖 `mobile.main` 子模块）。

## 3. 导入与 re-export

- 跨模块用绝对导入（`from g0_core.json_values import parse_json_or`）；同包内用相对导入（`from .errors import InvalidHistory`）。
- 禁止通配符导入；禁止在函数内做可以放到文件顶部的导入（拼写/平台探测等有意为之的除外）。
- `__init__.py` 只做 re-export；不要在里面写逻辑。
- 删除未使用的导入；类型只用字符串注解/`TYPE_CHECKING` 时才做的导入保留在类型检查块里。
- 不要为了省一行而把多个职责塞进一个 import 行；按来源模块分组。

## 4. 类型与数据建模

- 全量类型标注；Python 3.14 语法（`str | None`、内置泛型 `list[str]`、`dataclass(slots=True)`）。
- 纯数据用 `@dataclass(frozen=True, slots=True)`；可变状态用 `@dataclass(slots=True)`。
- 模块间契约用 `Protocol`（如 `Model`、`Tool`、`Codec`、`AgentStateLike`），不要依赖具体实现类。
- 状态/枚举用 `Enum` 或 `StrEnum`；值需要持久化时明确 `text()` / `parse()` 映射。
- 不使用 `Any` 作为普通数据字段类型；只在外部 JSON 边界或测试里使用。

## 5. 控制流与可读性

- 先校验、早返回（guard clause）；正常路径放在最后。
- **`match` 只用于 3 个及以上分支的结构化匹配**；1–2 个分支改回 `if` / `elif` / `else`。不要机械直译其他语言的 union/switch。
- `isinstance` 用于简单的类型判断；需要解构多个字段时用 `match`。
- 避免双重 `for` 嵌套：能用推导式、`dict` 分组、`itertools` 或辅助函数拉平的都拉平。
- 同一张“错误/状态码 → HTTP”映射只保留一份；路由层只做边界转换。
- 一个函数一个职责；长函数优先拆纯函数。单个文件也要按职责拆，不要超过一个 shim/all-in-one 文件。

## 6. 错误与边界

- 领域错误用明确的异常类（`CodedError` 子类或 `CodedError(code, message, status)`）；不要用裸 `Exception` 传递业务错误。
- 边界层（HTTP 路由、存储）统一把错误映射成稳定 `{code, message}` 信封；不要在每个 handler 重复写映射表。
- 捕获 `Exception` 必须带注释说明为什么在这里兜底（工具失败、持久化失败等不阻塞主流程的场景）。
- 不要吞掉取消（`Cancelled`）或 `SystemExit`/`KeyboardInterrupt`。

## 7. 文档与注释

- 每个非 `__init__` 模块有模块 docstring，说明职责、分层/边界或关键不变量。
- 公开类、函数、方法都要有简短 docstring（说明做什么；参数/返回/异常在语义不明显时写）。
- 每个测试函数必须有 docstring，说明它钉住的行为。
- 注释只写实现本身与维护者需要的内容：为什么这样做、边界条件、不变量。**禁止出现“与 Zig 相同/对应 Zig/其他语言如何实现”之类的字样**。
- 注释用中文，代码标识符用英文。

## 8. 测试

- 测试与源码分离：`pkgs/tests/<顶层模块名>/test_<模块>.py`；测试文件名必须全局唯一（pytest `--import-mode=importlib`）。
- pytest 配置在 `pkgs/pyproject.toml`（`addopts = "-q -p no:cacheprovider --import-mode=importlib --strict"`，`pythonpath = [".", ".deps"]`）。
- 每个测试函数写 docstring；断言具体的行为与边界。
- 结构约束用守护测试固化：
  - `tests/g0_core/test_g0_core_layout.py` 检查嵌套 `__init__.py`、`__init__.py` 只 re-export、无 `__all__`、无少于 3 case 的 `match`。
- 修改任何模块后必须跑：
  - `cd pkgs && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/`
  - `cd pkgs && .deps/bin/ty check --extra-search-path .deps`
- 禁止产生 `.pyc` / `__pycache__`：始终设置 `PYTHONDONTWRITEBYTECODE=1`；`pkgs/.deps/` 与缓存目录在 `.gitignore` 里。

## 9. 工具链

- 类型检查器：Astral `ty`（二进制 `pkgs/.deps/bin/ty`，配置 `pkgs/ty.toml`；命令必须带 `--extra-search-path .deps`）。ty 只做类型检查，不检查目录布局/`match` 分支数等代码规范——这些由 pytest 守护测试负责。
- 依赖安装在 `pkgs/.deps/`；`pyproject.toml` 不声明项目依赖锁文件时以 `.deps` 为准。
- 前端（`apps/mobile/web`）构建/检查/测试命令在 `apps/mobile/web/package.json`；后端 dev 启动统一走仓库根 `justfile`。

## 10. 审查流程（Review Procedure）

审查范围是 `pkgs/` 下所有 `.py`（排除 `.deps`）时，按顺序执行并给出证据：

1. 布局检查：顶层模块是否各有一个 `__init__.py`？是否有嵌套 `__init__.py`？`__init__.py` 是否有非 re-export 代码或 `__all__`？
2. 命名检查：是否存在 `root.py`/`mod.py`/`helper.py`/`utils.py` 等聚合杂物名？同名文件是否职责冲突？私有辅助是否语义明确？
3. 导入检查：是否有未使用导入、跨层反向依赖、会被 `__init__` 遮蔽的同名子模块？
4. 控制流检查：是否有少于 3 个 case 的 `match`？是否有双重 `for` 嵌套？是否重复维护错误映射表？
5. 类型检查：`ty check --extra-search-path .deps` 是否全绿？
6. 文档检查：模块/公开类/函数/方法/测试函数是否都有 docstring？注释里是否有其他语言对照？
7. 测试：`PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/` 全绿；`__pycache__`/`.pyc` 为 0。

输出格式：

```
## Review: <scope>
### Critical
- <file>:<line> [rule] problem → fix
### Medium
- ...
### Low
- ...
### Verification
<commands and results>
```

## References

调研来源（外部规范与仓库约定）：

- https://github.com/Mindrally/skills/blob/main/python/SKILL.md
- https://github.com/Mamut1195/python-quality-standards/blob/main/SKILL.md
- https://github.com/leogallego/claude-skill-python-pep8/tree/main/skills
- https://github.com/zaripych/skills-python-refactor/blob/main/SKILL.md
- https://github.com/elmusleh/template/blob/main/docs/ai-project-structure.md
- https://peps.python.org/pep-0008/
- https://peps.python.org/pep-0020/
