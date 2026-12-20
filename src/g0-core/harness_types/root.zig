//! Harness 共享契约：记录、工具接口、模型接口与上下文策略参数。
pub const model = @import("model_contract.zig");
pub const tool = @import("tool_contract.zig");
pub const record = @import("record.zig");
pub const context_options = @import("context_options.zig");

pub const Model = model.Model;
pub const RequestConfig = model.RequestConfig;
pub const Thinking = model.Thinking;
pub const ModelSession = model.ModelSession;
pub const ModelFactory = model.ModelFactory;
pub const Tool = tool.Tool;
pub const model_contract = model;
pub const tool_contract = tool;
pub const record_types = record;
pub const Record = record.Record;
