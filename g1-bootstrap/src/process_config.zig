//! 进程级配置：监听地址、静态前端根、数据目录与日志级别。
//! 这些不属于任何业务包，由产品在启动时与本域的 config spec 一起加载。
const config = @import("config");

pub const process_config: config.Set = &.{
    .{ .key = "config.server.listen", .env = "KYMIDO_LISTEN", .fallback = "127.0.0.1:3000" },
    .{ .key = "config.server.web_root", .env = "KYMIDO_WEB_ROOT", .fallback = "apps/server/web/dist" },
    .{ .key = "config.server.log_level", .env = "KYMIDO_LOG_LEVEL", .fallback = "info" },
    .{ .key = "config.paths.data_dir", .env = "KYMIDO_DATA_DIR", .fallback = ".kymido" },
};
