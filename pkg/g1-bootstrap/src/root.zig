//! bootstrap：进程启动装配。只消费 Foundation 的 config 与 integrations 的
//! 跨域能力模块；apps 依赖 bootstrap，bootstrap 不被业务包或 Foundation 依赖。

/// 进程级配置组：监听地址、静态前端根、数据目录、日志级别。
pub const process_config = @import("process_config.zig").process_config;

test {
    _ = process_config;
}
