//! 原生 Harness 记录的 HTTP 视图投影：领域状态留在 Host 内。
//! 输出形状声明在 core dto 的 Harness 家族里，与事件编码共用。
const std = @import("std");
const dto = @import("dto.zig");
const harness_runtime = @import("harness_runtime");
const Host = harness_runtime.Runtime;
const event = @import("event.zig");

const Session = struct {
    sessionId: []const u8,
    cwd: []const u8,
    /// git 仓库根：从 cwd 向上第一个包含 .git 的目录；不在仓库里时为 null。
    repoRoot: ?[]const u8,
    title: ?[]const u8,
    archived: bool,
    pinned: bool,
    status: []const u8,
    lastStop: ?[]const u8,
    lastActiveAt: ?i64,
    workspaceId: ?[]const u8,
};
/// 从 host.listDirectories 的返回类型反推 Listing，避免依赖 native root 未导出的模块。
const workspace = struct {
    const Listing = @typeInfo(@TypeOf(@as(*Host, undefined).listDirectories)).@"fn".return_type.?;
};

pub fn sessions(a: std.mem.Allocator, io: std.Io, host: *Host) ![]Session {
    const records = try host.listSessions(a, .{});
    const result = try a.alloc(Session, records.len);
    for (records, result) |record, *view| view.* = .{
        .sessionId = try std.fmt.allocPrint(a, "{d}", .{record.id}),
        .cwd = record.cwd,
        .repoRoot = try gitRoot(a, io, record.cwd),
        .title = record.title,
        .archived = record.archived,
        .pinned = record.pinned_at != null,
        .status = if (record.archived) "archived" else if (host.isRunning(record.id)) "running" else record.last_stop orelse "idle",
        .lastStop = record.last_stop,
        .lastActiveAt = record.last_active_at,
        .workspaceId = if (record.workspace_id) |id| try std.fmt.allocPrint(a, "{d}", .{id}) else null,
    };
    return result;
}

/// 从工作目录向上查找 git 仓库根：普通仓库是 .git 目录所在的目录，
/// worktree / 子模块的 .git 是文件，按其中的 gitdir 归到主仓库。
/// 找不到仓库时返回 null；结果由调用方释放。
fn gitRoot(a: std.mem.Allocator, io: std.Io, cwd: []const u8) !?[]const u8 {
    const fs = std.Io.Dir.cwd();
    var current: []const u8 = cwd;
    while (current.len > 0) {
        const marker = try std.fs.path.join(a, &.{ current, ".git" });
        defer a.free(marker);
        if (fs.statFile(io, marker, .{})) |info| {
            if (info.kind == .file) {
                if (fs.readFileAlloc(io, marker, a, .limited(4096))) |content| {
                    defer a.free(content);
                    if (gitdirRoot(content)) |root| return try a.dupe(u8, root);
                } else |_| {}
            }
            return try a.dupe(u8, current);
        } else |_| {}
        current = std.fs.path.dirname(current) orelse break;
    }
    return null;
}

/// 解析 ".git" 文件里的 `gitdir: <路径>`：worktree 指向主仓库的
/// `.git/worktrees/<名>`，子模块指向父仓库的 `.git/modules/<名>`；
/// 取 `.git` 之前的部分作为仓库根，无法解析时返回 null。
fn gitdirRoot(content: []const u8) ?[]const u8 {
    const line = std.mem.trim(u8, content, " \t\r\n");
    const prefix = "gitdir:";
    if (!std.mem.startsWith(u8, line, prefix)) return null;
    const gitdir = std.mem.trim(u8, line[prefix.len..], " \t\r\n");
    var end = gitdir.len;
    while (std.mem.lastIndexOf(u8, gitdir[0..end], "/.git")) |index| {
        const rest = gitdir[index + "/.git".len ..];
        if (rest.len == 0 or rest[0] == '/') return if (index == 0) null else gitdir[0..index];
        end = index;
    }
    return null;
}

const Workspace = struct { workspaceId: []const u8, path: []const u8, title: []const u8 };

pub fn workspaces(a: std.mem.Allocator, host: *Host) ![]Workspace {
    const records = try host.listWorkspaces(a);
    const result = try a.alloc(Workspace, records.len);
    for (records, result) |record, *view| view.* = .{
        .workspaceId = try std.fmt.allocPrint(a, "{d}", .{record.id}),
        .path = record.path,
        .title = record.title,
    };
    return result;
}

/// 历史投影：final 是独立 kind（不是 assistant 别名）；turn_end 不再被吞掉，
/// 携带 turnId/stopReason/error，让重放能区分成功、失败、取消与 final_missing。
/// summary 是压缩检查点，不进 UI 历史。
pub fn history(a: std.mem.Allocator, host: *Host, id: u64) ![]event.HistoryMessage {
    _ = try host.isArchived(id);
    const records = try host.loadHistory(id, a);
    var messages: std.ArrayList(event.HistoryMessage) = .empty;
    var current_turn: ?u64 = null;
    var turn_started_at: ?i64 = null;
    for (records) |record| {
        if (current_turn == null or record.turn_id != current_turn.?) {
            current_turn = record.turn_id;
            turn_started_at = if (record.created_at > 0) record.created_at else null;
        }
        const message: event.HistoryMessage = switch (record.part) {
            .input => |text| .{ .seq = record.id, .turnId = record.turn_id, .kind = "input", .text = text },
            .assistant => |text| .{ .seq = record.id, .turnId = record.turn_id, .kind = "assistant", .text = text },
            .final => |text| .{ .seq = record.id, .turnId = record.turn_id, .kind = "final", .text = text },
            .reasoning => |text| .{ .seq = record.id, .turnId = record.turn_id, .kind = "reasoning", .text = text },
            .tool_call => |call| .{
                .seq = record.id,
                .turnId = record.turn_id,
                .kind = "tool_call",
                .toolCallId = call.id,
                .toolName = call.name,
                .toolKind = event.toolKind(call.name),
                .toolTitle = try std.fmt.allocPrint(a, "{s} {s}", .{ call.name, event.previewArg(call.arguments) }),
                .toolInput = call.arguments,
            },
            .tool_result => |result| .{
                .seq = record.id,
                .turnId = record.turn_id,
                .kind = "tool_result",
                .toolCallId = result.call_id,
                .toolOutput = result.output,
                .toolFailed = result.failed,
            },
            .turn_end => |reason| .{
                .seq = record.id,
                .turnId = record.turn_id,
                .kind = "turn_end",
                .stopReason = event.stopWire(reason),
                .@"error" = event.stopError(reason),
                .elapsedMs = if (turn_started_at) |started| blk: {
                    if (record.created_at < started) break :blk null;
                    break :blk record.created_at - started;
                } else null,
            },
            .summary => continue,
        };
        try messages.append(a, message);
    }
    return messages.items;
}

/// 目录列表投影：ui 的 WireDirListing 按 camelCase 消费 hasChildren。
pub fn directories(a: std.mem.Allocator, listing: workspace.Listing) !dto.HarnessDirectoriesView {
    const dirs = try a.alloc(dto.HarnessDirEntryView, listing.dirs.len);
    for (listing.dirs, dirs) |entry, *view| view.* = .{
        .name = entry.name,
        .path = entry.path,
        .has_children = entry.hasChildren,
    };
    return .{ .home = listing.home, .path = listing.path, .dirs = dirs };
}

pub const SessionRow = event.SessionRow;
pub const WorkspaceRow = event.WorkspaceRow;
pub const HistoryMessage = event.HistoryMessage;

test "gitRoot 向上找到仓库根，没有 .git 时返回 null" {
    var tmp = std.testing.tmpDir(.{});
    defer tmp.cleanup();
    try tmp.dir.createDirPath(std.testing.io, "repo/.git");
    try tmp.dir.createDirPath(std.testing.io, "repo/sub/dir");
    try tmp.dir.createDirPath(std.testing.io, "plain/dir");
    const process_cwd = try std.process.currentPathAlloc(std.testing.io, std.testing.allocator);
    defer std.testing.allocator.free(process_cwd);
    const base = try std.fs.path.resolveAlloc(std.testing.allocator, &.{ process_cwd, std.testing.TmpDir.parent_dir_path, &tmp.sub_path });
    defer std.testing.allocator.free(base);

    const inside = try std.fs.path.join(std.testing.allocator, &.{ base, "repo/sub/dir" });
    defer std.testing.allocator.free(inside);
    const expected = try std.fs.path.join(std.testing.allocator, &.{ base, "repo" });
    defer std.testing.allocator.free(expected);
    const root = try gitRoot(std.testing.allocator, std.testing.io, inside);
    defer if (root) |value| std.testing.allocator.free(value);
    try std.testing.expectEqualStrings(expected, root.?);

    // worktree 的 .git 是文件：按 gitdir 归到主仓库，而不是各自成组。
    try tmp.dir.createDirPath(std.testing.io, "main/.git/worktrees/wt");
    try tmp.dir.createDirPath(std.testing.io, "wt/sub");
    const gitdir_line = try std.fmt.allocPrint(std.testing.allocator, "gitdir: {s}/main/.git/worktrees/wt\n", .{base});
    defer std.testing.allocator.free(gitdir_line);
    try tmp.dir.writeFile(std.testing.io, .{ .sub_path = "wt/.git", .data = gitdir_line });
    const worktree = try std.fs.path.join(std.testing.allocator, &.{ base, "wt/sub" });
    defer std.testing.allocator.free(worktree);
    const main_expected = try std.fs.path.join(std.testing.allocator, &.{ base, "main" });
    defer std.testing.allocator.free(main_expected);
    const worktree_root = try gitRoot(std.testing.allocator, std.testing.io, worktree);
    defer if (worktree_root) |value| std.testing.allocator.free(value);
    try std.testing.expectEqualStrings(main_expected, worktree_root.?);

    // 仓库根目录外（没有 .git 的祖先）返回 null；临时目录位于本仓库工作区内，
    // 所以用文件系统根下的不存在路径作为“不在任何仓库里”的样本。
    const outside = "/kymido-no-such-checkout/sub/dir";
    const none = try gitRoot(std.testing.allocator, std.testing.io, outside);
    defer if (none) |value| std.testing.allocator.free(value);
    try std.testing.expectEqual(@as(?[]const u8, null), none);
}
