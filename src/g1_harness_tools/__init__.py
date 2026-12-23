"""g1_harness_tools —— 内置工具与注册表。仅 re-export。

目录：
- `read/`、`write/`：文件读写
- `grep/`：内容搜索（rg 子进程优先，回退纯 Python）
- `shell/`：bash / pwsh 执行与解释器探测
- `builder.py` / `preset.py` / `platform_profile.py`：按主机能力装配工具集
- `args.py` / `paths.py` / `results.py`：参数解析、cwd 边界与结果构造
"""

from . import grep, read, write
from .args import ArgsError, parse_args
from .grep.grep import GrepTool, tool as grep_tool
from .paths import OutsideCwd, resolve_in_cwd
from .platform_profile import PlatformProfile
from .preset import ToolName, UsagePreset
from .read.read import ReadTool, tool as read_tool
from .shell.bash import BashTool
from .shell.discovery import find_bash, find_pwsh
from .shell.pwsh import PwshTool
from .write.write import WriteTool, tool as write_tool
