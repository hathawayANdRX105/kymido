"""探针：在真实 harness 循环里抓上游 finish_reason 的实际取值（不改任何产品代码）。

做法：monkeypatch sse.Accumulator.finish，打完 finish_reason 再放行，跑一遍
agent_eval 的任务，打印「每次模型响应的 finish_reason / 有无正文 / 有几个调用」序列。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from g1_model_request import sse as sse_mod  # noqa: E402

_seen: list[tuple[str | None, bool, int]] = []
_orig_finish = sse_mod.Accumulator.finish


def patched(self):
    _seen.append((self._finish_reason, bool("".join(self._text).strip()), len([c for c in self._calls if c.name])))
    return _orig_finish(self)


sse_mod.Accumulator.finish = patched  # type: ignore[method-assign]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_eval  # noqa: E402

task = next(t for t in agent_eval.TASKS if t.name == sys.argv[1] if len(sys.argv) > 1) if len(sys.argv) > 1 else agent_eval.TASKS[0]
model = os.environ.get("EVAL_MODEL", "")
result = agent_eval.run_task(task, model, os.environ["EVAL_BASE_URL"], os.environ["EVAL_API_KEY"])
print(f"task={task.name} reason={result['reason']}")
print(f"{'finish_reason':<16} {'has_text':<9} {'calls'}")
for finish, text, calls in _seen:
    print(f"{str(finish):<16} {str(text):<9} {calls}")
