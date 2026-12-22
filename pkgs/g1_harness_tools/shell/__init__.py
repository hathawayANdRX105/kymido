"""shell 工具包：命令语言探测与子进程执行。仅 re-export。"""

from .bash import BashTool, describe_bash, tool_for as bash_tool_for
from .discovery import find_bash, find_pwsh
from .execute import Executable, HostOs, Interpreter, run_process
from .pwsh import PwshTool
