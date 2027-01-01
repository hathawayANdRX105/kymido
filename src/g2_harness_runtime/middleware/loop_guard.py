"""LoopGuard 阶段：按签名去重的循环检测（含规范化签名与结果记账）。"""

from __future__ import annotations

import json
from collections import deque

from g0_core.harness_types.tool_contract import Call, Result

from .contract import CallContext, Rejected


def _signature(call: Call) -> str:
    """一次调用的规范化签名：工具名 + 参数键排序后的紧凑 JSON（值原样）。

    参数不是合法 JSON 时退化为原文（仍然可比较，只是不排序）。
    """
    try:
        parsed = json.loads(call.arguments)
    except (ValueError, TypeError):
        return f"{call.name}:{call.arguments}"
    if isinstance(parsed, dict):
        body = json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    else:
        body = json.dumps(parsed, ensure_ascii=False)
    return f"{call.name}:{body}"


class LoopGuard:
    """循环检测阶段：滑动窗口内按签名统计，成功重复与失败重试分开计数。

    - 成功重复：窗口（默认最近 8 次）内同一签名已成功出现 2 次，本次是第 3 次
      → 拒绝（「检测到重复调用循环，请改变做法或收尾」）；
    - 失败重试：同一失败签名最多 2 次，第 3 次拒绝（失败后重试一次是合法动作）。
    """

    def __init__(self, window: int = 8, max_repeats: int = 2, max_failure_retries: int = 2) -> None:
        """window 是滑动窗口长度；max_repeats 是成功签名允许的重复次数；失败重试单独计。"""
        self._window = window
        self._max_repeats = max_repeats
        self._max_failure_retries = max_failure_retries
        self._recent: deque[tuple[str, bool]] = deque()
        # 失败签名 → 已失败次数；跨窗口保留（失败重试通常紧邻，窗口会误清）。
        self._failures: dict[str, int] = {}

    def run(self, call: Call, ctx: CallContext) -> Call | Rejected:
        """按签名查窗口：成功重复或失败重试超限都拒绝。"""
        signature = _signature(call)
        successes = sum(1 for seen, ok in self._recent if seen == signature and ok)
        if successes >= self._max_repeats:
            return Rejected("loop detected: the same call already succeeded. Change approach or wrap up.")
        failures = self._failures.get(signature, 0)
        if failures >= self._max_failure_retries:
            return Rejected("loop detected: the same call kept failing. Change approach or wrap up.")
        return call

    def observe(self, call: Call, result: Result) -> None:
        """结果侧记账：记录本次签名与结果成败，维持滑动窗口。

        pipeline 阶段本身无结果入口；dispatch 在工具执行后调用这里。
        """
        signature = _signature(call)
        ok = not result.failed
        self._recent.append((signature, ok))
        while len(self._recent) > self._window:
            self._recent.popleft()
        if ok:
            self._failures.pop(signature, None)
        else:
            self._failures[signature] = self._failures.get(signature, 0) + 1
