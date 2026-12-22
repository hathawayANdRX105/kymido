"""g1_state —— 记录序列的只读投影与归并语义。仅 re-export。"""

from .view import (
    Reducer,
    View,
    current_turn_start,
    last_summary,
    reducer_of,
    visible_start,
)
