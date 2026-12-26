"""g1_harness_tools —— 内置工具与注册表。仅 re-export。

一个工具 = 一个子目录或单个代码文件：
- `read/`、`write/`：文件读写
- `grep/`：内容搜索（rg 子进程优先，回退纯 Python）
- `shell/`：bash / pwsh 执行与解释器探测
- `common/`：共享小件（参数解析、cwd 边界、结果构造）
- `assembly/`：装配与门控（builder / preset / platform_profile / gating）
- `context/`：内部压缩会话的白名单写入工具（`context` 单工具，
  action 分发 write_summary / add_segment / add_item / commit）
- `goal_tool.py`：双层任务声明（主线目标 + 任务焦点）工具
- `session_history.py`：压缩后按 seq 查回历史的只读工具（自包含：只 import
  公共设施，不 import 其他工具）

调用拦截 pipeline 不在这里：那是横切设施不是工具，见 g2_harness_runtime.middleware。
"""

from . import grep, read, write
from .assembly.builder import BuildError, Diagnostic, Toolset, build
from .assembly.gating import FLAG_COMPACTED, FLAG_COMPACTION_TOOLING, ToolGate, ToolsetSpec, resolve_turn_tools
from .assembly.platform_profile import PlatformProfile
from .assembly.preset import ToolName, UsagePreset
from .common.args import ArgsError, parse_args
from .common.paths import OutsideCwd, resolve_in_cwd
from .context.state import CompactionSessionTools, CompactionState
from .context.tools import INNER_TOOL_NAMES, build_inner_tools
from .grep.grep import GrepTool, tool as grep_tool
from .goal_tool import GOAL_DESCRIPTION, GOAL_NAME, GoalTool
from .help_tool import HELP_DESCRIPTION, HELP_NAME, HelpTool
from .read.read import ReadTool, tool as read_tool
from .session_history import SESSION_HISTORY_DESCRIPTION, SESSION_HISTORY_NAME, SessionHistoryTool, entry_one_line
from .shell.bash import BashTool
from .shell.discovery import find_bash, find_pwsh
from .shell.pwsh import PwshTool
from .write.write import WriteTool, tool as write_tool
