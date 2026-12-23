"""进程级配置聚合：监听、静态前端根、数据目录、认证与 Harness 参数。"""

from __future__ import annotations

from g0_core.config import Config, ConfigSet, Spec, load_all

PROCESS_SPEC: ConfigSet = (
    Spec("config.server.listen", "KYMIDO_LISTEN", "127.0.0.1:3000"),
    Spec("config.server.web_root", "KYMIDO_WEB_ROOT", "apps/mobile/web/dist"),
    Spec("config.server.log_level", "KYMIDO_LOG_LEVEL", "info"),
    Spec("config.paths.data_dir", "KYMIDO_DATA_DIR", ".kymido"),
)

AUTH_SPEC: ConfigSet = (Spec("config.auth.jwt_secret", "KYMIDO_JWT_SECRET", ""),)

HARNESS_SPEC: ConfigSet = (
    Spec("config.harness.enabled", "KYMIDO_HARNESS_ENABLED", "false"),
    Spec("config.harness.owner_key", "KYMIDO_HARNESS_OWNER_KEY", ""),
    Spec("config.harness.cwd", "KYMIDO_HARNESS_CWD", ""),
    Spec("config.harness.preset", "KYMIDO_HARNESS_PRESET", ""),
    Spec("config.harness.max_concurrent_sessions", "KYMIDO_HARNESS_MAX_CONCURRENT_SESSIONS", "128"),
)

SETS: tuple[ConfigSet, ...] = (PROCESS_SPEC, AUTH_SPEC, HARNESS_SPEC)


def load(args: list[str] | tuple[str, ...] | None = None, env: dict[str, str] | None = None) -> Config:
    """聚合进程、认证与 Harness 配置并应用环境变量覆盖。"""
    return load_all(tuple(args or ("kymido", "serve")), SETS, env=env)
