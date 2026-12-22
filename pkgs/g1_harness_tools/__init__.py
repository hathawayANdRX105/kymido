"""g1_harness_tools —— 内置工具与注册表。仅 re-export。

目录：
- `read/`、`write/`：文件读写
- `grep/`：内容搜索（rg 子进程优先，回退纯 Python）
- `shell/`：bash / pwsh 执行与解释器探测
- `builder.py` / `preset.py` / `platform_profile.py`：按主机能力装配工具集
"""

from . import grep, read, write
from .grep.grep import GrepTool, tool as grep_tool
from .platform_profile import PlatformProfile
from .preset import ToolName, UsagePreset
from .read.read import ReadTool, tool as read_tool
from .shell import BashTool, PwshTool, find_bash, find_pwsh
from .utils import ArgsError, OutsideCwd, parse_args, resolve_in_cwd
from .write.write import WriteTool, tool as write_tool
