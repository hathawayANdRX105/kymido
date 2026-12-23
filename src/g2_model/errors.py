"""模型管理面的领域错误。"""

from __future__ import annotations

from g0_core.core import CodedError


class ModelError(CodedError):
    """模型校验/查找失败；`code` 标识原因，`message` 是稳定文本。"""
