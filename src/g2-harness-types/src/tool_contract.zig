//! 工具契约：所有工具（内置、MCP、子代理）适配的唯一接口。
const std = @import("std");

pub const Tool = struct {
    name: []const u8,
    description: []const u8,
    /// 风险级别；dispatch 目前只透传，未来写工具需要审批时在此拦截。
    risk: Risk,
    /// 发给模型的参数 schema；dispatch 前按它校验 arguments。
    parameters: Parameters = .{},
    /// 有状态工具（MCP client 等）的自有状态；无状态工具留 null，
    /// invoke 时会拿到一个共享占位指针，invoke_fn 不得解引用。
    context: ?*anyopaque = null,
    invoke_fn: ?*const fn (context: *anyopaque, allocator: std.mem.Allocator, call: Call, env: Env) Error!Result = null,

    pub const Risk = enum { read, write };

    /// 执行环境：调度层每次调用时传入，工具不自己持有。
    pub const Env = struct {
        io: std.Io,
        cwd: []const u8,
    };

    pub const Parameters = struct {
        properties: []const Property = &.{},
        required: []const []const u8 = &.{},

        pub const Property = struct {
            name: []const u8,
            kind: Kind,
            description: []const u8,

            pub const Kind = enum {
                string,
                integer,
                boolean,

                pub fn jsonName(self: Kind) []const u8 {
                    return switch (self) {
                        .string => "string",
                        .integer => "integer",
                        .boolean => "boolean",
                    };
                }
            };
        };
    };

    pub const Call = struct { id: []const u8, name: []const u8, arguments: []const u8 };
    pub const Result = struct { call_id: []const u8, output: []const u8, failed: bool };

    pub const Error = std.mem.Allocator.Error || error{ Denied, Failed };

    pub fn invoke(self: Tool, allocator: std.mem.Allocator, call: Call, env: Env) Error!Result {
        const invoke_fn = self.invoke_fn orelse return error.Failed;
        const context = self.context orelse @as(*anyopaque, @ptrCast(&stateless_context));
        return invoke_fn(context, allocator, call, env);
    }

    var stateless_context: u8 = 0;
};
