// time —— 控制台各页面共用的 UTC 日期运算。
//
// 后端按 UTC 日对 `usage_logs.created_at` 分桶，因此这里的每个窗口都
// 基于 `YYYY-MM-DD` 键：这些键的字典序比较即日期
// 比较，从而让派生计算免于额外分配。

export const DAY_MS = 24 * 60 * 60 * 1000

/** 时间戳或日期的 UTC 日键（`YYYY-MM-DD`）。 */
export function utcDayKey(value: string | Date): string {
	return (typeof value === 'string' ? value : value.toISOString()).slice(0, 10)
}

/** 以 `anchor` 截止的 `days` 个 UTC 日的当前窗口与上一窗口边界。 */
export function dayWindow(
	anchor: string,
	days: number,
): { from: string; to: string; previousFrom: string; previousTo: string } {
	const anchorMs = new Date(`${anchor}T00:00:00Z`).getTime()
	return {
		from: utcDayKey(new Date(anchorMs - (days - 1) * DAY_MS)),
		to: anchor,
		previousFrom: utcDayKey(new Date(anchorMs - (2 * days - 1) * DAY_MS)),
		previousTo: utcDayKey(new Date(anchorMs - days * DAY_MS)),
	}
}

/** 后端的 `end` 是开区间：即 `day` 次日的 00:00Z。 */
export function utcDayAfter(day: string): string {
	return new Date(Date.parse(`${day}T00:00:00Z`) + DAY_MS).toISOString()
}

/** 今日的 UTC 日键 —— 刻意做成非响应式（由调用方自行选择响应性）。 */
export function todayUtc(): string {
	return new Date().toISOString().slice(0, 10)
}
/** 本地显示时间戳：`YYYY.MM.DD HH:mm`；格式非法的输入原样显示。 */
export function formatMinuteStamp(value: string): string {
	const date = new Date(value)
	if (Number.isNaN(date.getTime())) return value || '—'
	const pad = (part: number) => String(part).padStart(2, '0')
	return `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
