//! Harness 运行时：Agent 状态机、会话调度器与模型请求实现。
pub const types = @import("core").harness_types;
pub const Model = types.Model;
pub const Tool = types.Tool;
pub const agent = @import("agent.zig");
pub const scheduler = @import("scheduler.zig");
// 模型请求编码 / SSE 解析 / 内嵌 gateway 调用属于运行时能力，放在 runtime 内聚。
pub const model = @import("model.zig");
pub const OpenAiModel = model.OpenAiModel;
pub const OpenAiConfig = model.OpenAiConfig;
pub const Gateway = model.Gateway;

pub const Agent = agent.Agent;
pub const AgentState = agent.AgentState;
pub const AgentEvent = agent.AgentEvent;
pub const Snapshot = agent.Snapshot;
pub const Record = agent.Record;
pub const Part = agent.Part;
pub const Summary = agent.Summary;
pub const StopReason = agent.StopReason;
pub const Observer = agent.Observer;
pub const ToolEvent = agent.ToolEvent;
pub const ToolObserver = agent.ToolObserver;
pub const Control = agent.Control;
pub const Scheduler = scheduler.Scheduler;
pub const complete_task_name = agent.complete_task_name;
pub const host = @import("runtime.zig");
pub const Runtime = host.Runtime;
pub const Config = host.Config;
pub const PreparedTurn = host.PreparedTurn;
pub const TurnSlot = host.TurnSlot;
pub const workspace = @import("workspace.zig");
pub const Storage = @import("harness_storage").Storage;
pub const Context = @import("harness_context");

test {
    _ = agent;
    _ = scheduler;
    _ = model;
    _ = host;
    _ = workspace;
}
