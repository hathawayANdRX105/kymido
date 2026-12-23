"""g3_config —— 进程级配置聚合。仅 re-export；实现见 config.py。"""

from g0_core.config import Config

from .config import AUTH_SPEC, HARNESS_SPEC, PROCESS_SPEC, SETS, load
