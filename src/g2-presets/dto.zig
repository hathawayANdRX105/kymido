//! 预设的线上视图形状。
pub const PresetView = struct {
    key: []const u8,
    kind: []const u8,
    name: []const u8,
    body: []const u8,
    format: []const u8 = "text",
    created_at: []const u8 = "",
    updated_at: []const u8 = "",
};

pub const PresetPage = struct {
    items: []const PresetView,
    total: usize,
    page: usize,
    size: usize,
};

