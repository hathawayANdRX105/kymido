//! 探测和执行共用 shell 路径及解释器类型，使工具绑定已确认的主机能力。

pub const HostOs = enum {
    linux,
    macos,
    windows,
    android,
    ios,
    other,
};

pub const Interpreter = enum {
    bash,
    posix,
    powershell,
};

pub const Executable = struct {
    executable: []const u8,
    interpreter: Interpreter,
};

test {
    _ = @import("execute.zig");
}
