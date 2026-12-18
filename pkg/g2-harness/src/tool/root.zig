//! 工具模块入口（Zig 惯例）：工具契约 + 内置工具注册表。
//!
//! 层次上 Tool 契约与 Model / Storage 平级，都是「资源」：
//! Agent 直接消费它，Scheduler 透传它；所以放在 src/tool/ 而不是 runtime/，
//! 否则资源层会反向依赖调度层。
//!
//! - `root.zig`（本文件）：Tool / Env / Parameters / Call / Result 契约
//!   与内置工具 registry。契约放这里而不是单独文件：它是整个模块的定义，
//!   读工具实现的人从入口就能看到要实现什么。
//! - `utils.zig`：内置实现共用的 helper（参数解析、路径边界、测试夹具）。
//! - `read/` / `write/` / `grep/` / `shell/`：按平台装配的内置工具。
//!
//! `registry` 保留工具定义目录；运行入口应通过 ToolsetBuilder 按用途和平台装配。

const std = @import("std");
const builtin = @import("builtin");

/// 工具契约：所有工具（内置、MCP、子代理）适配的唯一接口。
/// 循环只看到 name / risk / parameters / invoke。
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
    /// cwd 是会话的工作目录——read/write/grep 以它为边界（词法归一化校验）；
    /// bash 拥有完整 shell 能力，cwd 只决定起始位置，不构成沙箱。
    pub const Env = struct {
        io: std.Io,
        cwd: []const u8,
    };

    /// 参数 schema 的最小描述——只覆盖工具参数用得到的类型。
    /// 这里是单一事实源：model 层把它序列化成 JSON schema 发给模型，
    /// dispatch 层按它校验模型传回的 arguments。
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

                /// JSON schema 里的类型名。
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
    /// 所有权：`call_id` 与 `output` 必须由传给 invoke 的 allocator 分配，
    /// 调用方（Agent.dispatch）负责 free；不得返回字面量或借用的切片。
    pub const Result = struct { call_id: []const u8, output: []const u8, failed: bool };

    pub const Error = std.mem.Allocator.Error || error{ Denied, Failed };

    pub fn invoke(self: Tool, allocator: std.mem.Allocator, call: Call, env: Env) Error!Result {
        const invoke_fn = self.invoke_fn orelse return error.Failed;
        const context = self.context orelse @as(*anyopaque, @ptrCast(&stateless_context));
        return invoke_fn(context, allocator, call, env);
    }

    /// 无状态工具共享的 context 占位。
    var stateless_context: u8 = 0;
};

const read = @import("read/read.zig");
const write = @import("write/write.zig");
const grep_supported = supportsGrep(builtin.os.tag, builtin.abi);
const grep = if (grep_supported) @import("grep/grep.zig") else struct {};
const bash = @import("shell/bash.zig");
const pwsh = @import("shell/pwsh.zig");

fn supportsGrep(os: std.Target.Os.Tag, abi: std.Target.Abi) bool {
    return switch (os) {
        .linux => !abi.isAndroid(),
        .macos, .windows => true,
        else => false,
    };
}

/// 保留静态定义供工具测试和底层调用方使用，启动入口通过 Builder 选择可用工具。
pub const registry: []const Tool = if (grep_supported)
    &.{ read.tool, write.tool, grep.tool, bash.tool, pwsh.tool }
else
    &.{ read.tool, write.tool, bash.tool, pwsh.tool };

/// 从定义目录查询稳定工具名，当前目标没有该定义时返回 null。
pub fn find(name: []const u8) ?Tool {
    for (registry) |registered| {
        if (std.mem.eql(u8, registered.name, name)) return registered;
    }
    return null;
}

test {
    _ = @import("utils.zig");
    _ = read;
    _ = write;
    if (grep_supported) _ = grep;
    _ = bash;
    _ = pwsh;
}

test "移动目标不装配本地 grep 工具" {
    try std.testing.expect(!supportsGrep(.linux, .android));
    try std.testing.expect(!supportsGrep(.ios, .simulator));
    try std.testing.expect(supportsGrep(.linux, .gnu));
    try std.testing.expect(supportsGrep(.macos, .none));
    try std.testing.expect(supportsGrep(.windows, .msvc));
}
