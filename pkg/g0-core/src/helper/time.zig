//! UTC 时间戳格式与校验：`YYYY-MM-DDThh:mm:ssZ`。
//! 只依赖 std；grant 有效期与用量窗口共用同一套规则。
const std = @import("std");

pub fn validTimestamp(text: []const u8) bool {
    if (text.len != 20 or text[4] != '-' or text[7] != '-' or text[10] != 'T' or
        text[13] != ':' or text[16] != ':' or text[19] != 'Z') return false;
    for ([_]usize{ 0, 1, 2, 3, 5, 6, 8, 9, 11, 12, 14, 15, 17, 18 }) |i| {
        if (!std.ascii.isDigit(text[i])) return false;
    }
    const month = std.fmt.parseInt(u8, text[5..7], 10) catch return false;
    const day = std.fmt.parseInt(u8, text[8..10], 10) catch return false;
    const hour = std.fmt.parseInt(u8, text[11..13], 10) catch return false;
    const minute = std.fmt.parseInt(u8, text[14..16], 10) catch return false;
    const second = std.fmt.parseInt(u8, text[17..19], 10) catch return false;
    return month >= 1 and month <= 12 and day >= 1 and day <= 31 and
        hour < 24 and minute < 60 and second <= 60;
}

/// 当前时刻的 UTC 时间戳文本，grant 发放时间与预算窗口用。
pub fn nowTimestamp(a: std.mem.Allocator, io: std.Io) ![]const u8 {
    return formatTimestamp(a, std.Io.Clock.real.now(io).toSeconds());
}

/// 时间戳文本加秒数，发放有效期的 duration 过期计算用。
pub fn addSeconds(a: std.mem.Allocator, text: []const u8, seconds: i64) ![]const u8 {
    return formatTimestamp(a, (try parseTimestamp(text)) + seconds);
}

/// 时间戳文本转 UTC 秒；格式非法或 1970 前的年份报错。
pub fn parseTimestamp(text: []const u8) !i64 {
    if (!validTimestamp(text)) return error.InvalidTimestamp;
    const year = try std.fmt.parseInt(u16, text[0..4], 10);
    const month = try std.fmt.parseInt(u16, text[5..7], 10);
    const day = try std.fmt.parseInt(u16, text[8..10], 10);
    const hour = try std.fmt.parseInt(u16, text[11..13], 10);
    const minute = try std.fmt.parseInt(u16, text[14..16], 10);
    const second = try std.fmt.parseInt(u16, text[17..19], 10);
    if (year < 1970) return error.InvalidTimestamp;

    const month_enum: std.time.epoch.Month = @fromBackingInt(@intCast(@as(u4, @intCast(month))));
    if (day > std.time.epoch.getDaysInMonth(year, month_enum)) return error.InvalidTimestamp;

    var days: i64 = 0;
    var cursor: u16 = 1970;
    while (cursor < year) : (cursor += 1) {
        days += if (std.time.epoch.isLeapYear(cursor)) 366 else 365;
    }
    var month_cursor: u16 = 1;
    while (month_cursor < month) : (month_cursor += 1) {
        const value: std.time.epoch.Month = @fromBackingInt(@intCast(@as(u4, @intCast(month_cursor))));
        days += std.time.epoch.getDaysInMonth(year, value);
    }
    days += day - 1;
    return days * @as(i64, std.time.epoch.secs_per_day) +
        @as(i64, hour) * 3600 + @as(i64, minute) * 60 + @as(i64, second);
}

/// UTC 秒转 `YYYY-MM-DDThh:mm:ssZ` 时间戳文本。
pub fn formatTimestamp(a: std.mem.Allocator, seconds: i64) ![]const u8 {
    const days = @divFloor(seconds, std.time.epoch.secs_per_day);
    const day_seconds: u17 = @intCast(@mod(seconds, std.time.epoch.secs_per_day));
    const year_day = (std.time.epoch.EpochDay{ .day = @intCast(days) }).calculateYearDay();
    const month_day = year_day.calculateMonthDay();
    const clock = std.time.epoch.DaySeconds{ .secs = day_seconds };
    return std.fmt.allocPrint(a, "{d:0>4}-{d:0>2}-{d:0>2}T{d:0>2}:{d:0>2}:{d:0>2}Z", .{
        year_day.year,
        @as(u8, @backingInt(month_day.month)),
        @as(u8, month_day.day_index) + 1,
        clock.getHoursIntoDay(),
        clock.getMinutesIntoHour(),
        clock.getSecondsIntoMinute(),
    });
}
