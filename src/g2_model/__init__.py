"""g2_model —— 模型管理面（渠道、模型、价格、探针、用量与目录投影）。仅 re-export。"""

from . import catalog, migrations, monitor_service, routing_config, upstream_probe, usage_service
from g0_core.catalog_types import Catalog
from .channel_service import ChannelError, ChannelPage, ChannelService, ChannelView
from .catalog import load_catalog
from .errors import ModelError
from .migrations import MIGRATIONS
from .model_service import ModelPage, ModelService, ModelView
from .monitor_service import (
    DAYS_FALLBACK,
    DAYS_MAX,
    HISTORY_SIZE_FALLBACK,
    MonitorError,
    MonitorProbeResult,
    MonitorService,
    normalize_days,
)
from .usage_service import UsageError, UsageEvent, UsageService, record_usage_event
