"""g1_harness_context —— 上下文压缩五阶段。仅 re-export 入口。"""

from .compaction import (
    Options,
    Stage,
    Thresholds,
    ViewPlan,
    add_summary_prefix,
    compact_if_needed,
    compact_in_turn,
    estimate_tokens,
    last_summary,
    summary_boundary,
    view_plan,
    view_tool_result,
    visible_start,
)
