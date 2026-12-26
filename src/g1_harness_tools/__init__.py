"""g1_harness_tools —— 内置工具与注册表。仅 re-export。

一个工具 = 一个子目录或单个代码文件：
- `read/`、`write/`：文件读写
- `grep/`：内容搜索（rg 子进程优先，回退纯 Python）
- `shell/`：bash / pwsh 执行与解释器探测
- `common/`：共享小件（参数解析、cwd 边界、结果构造）
- `assembly/`：装配与门控（builder / preset / platform_profile / gating）
- `context/`：压缩期写入面（write / drop / show / commit），只在内部压缩会话里可调
- `goal_tool.py`：任务状态（target 的 set/update/cancel/done/show + focus 的
  focus_next / focus_extend）——用声明出来的状态模拟节点工作流
- `session_history.py`：压缩后读取面（summary / list / query / read），压缩后解锁
- `help_tool.py`：常驻的用法查询（list / query），不走门控

设计骨架（改工具前先读）：读写分面、按状态解锁。写（context）只在压缩会话出现，
读（session_history）只在压缩之后出现，goal 与 help 常驻。工具描述进 system
prompt，是模型唯一的说明书：用自然语言散文写清「是什么、干嘛、每个 action 怎么
传参、注意事项」，必须与实现一致（参数名/默认值/边界/报错条件），并给示例。

空值参数口径（`common/args.py` 有全文）：模型常把「参数可省略」误解成传空串 ""，
于是可选参数变成 ""，要么类型校验失败要么被当成有效空字符串，模型反复调不出来就
陷入重复调用的幻觉循环。约定：空串 / 纯空白 / null 一律等于没传——可选参数由
dispatch 在校验前删掉走默认值（可省就忽略），必填参数不删由校验报缺失（不可以省
就报错）。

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
