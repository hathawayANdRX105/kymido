//! `src/` 的入口：测试根 + 对外模块根。
//!
//! Zig 只会运行「从测试根文件可达」的代码里的 test 块，所以这里把每个模块
//! 都 `@import` 一次，`zig build test` 才能收集到全部单元测试。
//!
//! 为什么不是 `main.zig`：`main.zig` 是可执行文件入口，测试根一旦放进去，
//! 跑测试就等于编译整个 exe；两者职责不同，分开更清楚。
//!
//! 同时这里也是 `tests/live.zig`（集成测试）通过命名模块 `mi_harness` 引用的
//! 模块根：集成测试在 tests/ 目录下，通过 `@import("mi_harness")` 拿到 src/
//! 的类型，不必把测试文件塞进 src/。需要对外暴露什么类型就在下面补一行。

pub const Model = @import("harness_types").Model;
pub const OpenAiModel = @import("harness_model").OpenAiModel;
pub const runtime = @import("harness_runtime");
pub const Agent = runtime.Agent;
pub const AgentState = runtime.AgentState;
pub const AgentEvent = runtime.AgentEvent;
pub const Record = runtime.Record;
pub const Part = runtime.Part;
pub const complete_task_name = runtime.complete_task_name;
pub const host = @import("host.zig");
pub const Scheduler = runtime.Scheduler;
pub const Storage = @import("harness_storage").Storage;
pub const Tool = @import("harness_tools").Tool;
pub const tool = @import("harness_tools");
pub const assembly = @import("harness_assembly");
pub const config = @import("harness_config");
pub const env = @import("harness_config").env_mod;
pub const context = @import("harness_context");
// 本仓集成：`config_spec` 是 kymido 配置加载器读取的进程级配置组，
// 上游 mi-harness 没有这一层（它自带 config/ 目录）。
pub const config_spec = @import("harness_config.zig").harness_config;

test {
    _ = Model;
    _ = Agent;
    _ = tool;
    _ = assembly;
    _ = @import("acp.zig");
    _ = Scheduler;
    _ = Storage;
    _ = env;
    _ = context;
    _ = config;
    _ = host;
}
