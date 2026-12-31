"""仓库级 pytest 钩子：测试运行期间不写 `.pyc`。

`just test` 与 CI 都带 `PYTHONDONTWRITEBYTECODE=1`，但直接跑 `python3 -m pytest`
（编辑器、脚本、临时调试）会往 `src/` 和 `tests/` 里撒满 `__pycache__`。
这个文件在收集阶段就关掉字节码缓存，并删掉 pytest 导入本文件时刚写出的那一个
`.pyc`，所以任何一种跑法都不会留下 `.pyc`。手动跑一次性脚本时用 `python3 -B`。
"""

import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
shutil.rmtree(Path(__file__).resolve().parent / "__pycache__", ignore_errors=True)
