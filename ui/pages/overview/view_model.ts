// 总览页视图模型——仅包含该页面特有的派生逻辑。
//
// 通用部分位于 `$helper`（按天运算、差值整形）；
// 本模块只保留总览页独有的知识：所选区间如何
// 映射到趋势行，以及面向卡片的视图形状。
//
// 窗口按 UTC 天划分，与后端分桶一致（对
// `usage_logs.created_at` 执行 `strftime('%Y-%m-%d', …)`）。它们锚定到实际存在
// 请求日志的最新一天，而非墙上时钟：当账本在“现在”之前若干天就停止时，
// 墙上时钟窗口会为确实有数据的区间渲染出空图表。
// 数据实时时锚点为今天，行为完全一致。
//
// 卡片文案规则（指标面板遵循同一形状）：
//   第 1 行（标签）  —— 仅用缩写，绝不写时间跨度；
//   末行（备注）    —— 数字所覆盖的周期。

import type { UsageTrendRowDto } from '$api'
import { toDelta, type Delta } from '$helper/format.js'
import { dayWindow, utcDayKey } from '$helper/time.js'

export type RangeDays = 7 | 30 | 90

export interface UsageTotals {
	/** 所选窗口内发过请求的去重用户数。 */
	activeUsers: number
	/** 其前一个等长窗口内的去重用户数（差值基线）。 */
	previousActiveUsers: number
	/** 任一排行触及后端 50 行上限时为 true。 */
	activeUsersCapped: boolean
}

export interface WindowStats {
	days: RangeDays
	/** 窗口内的令牌量（prompt + completion）——用量卡片。 */
	tokens: number
	/** 窗口内的请求数。 */
	calls: number
	/** 窗口的首个与末个 UTC 天（`YYYY-MM-DD`）。 */
	from: string
	to: string
	callsDelta: Delta | null
	/** 相对上一窗口的令牌量差值（精确值，无上限截断）。 */
	tokensDelta: Delta | null
}

export interface OverviewView {
	window: WindowStats
	/** 窗口范围内的合计（用量 / 活跃用户）。 */
	totals: UsageTotals
	/**
	 * 相对上一窗口的用户差值。排行被截断时为 null：
	 * 比较两个“50+”计数会是数据无法支撑的断言。
	 */
	activeUsersDelta: Delta | null
	/** 每个窗口的结束日：存在请求日志的最新一天。 */
	anchor: string
}

/** 账本中最新的一天；完全无行时为 null。 */
export function latestDayOf(rows: UsageTrendRowDto[]): string | null {
	return rows.reduce<string | null>((latest, row) => {
		const day = utcDayKey(row.bucket)
		return latest === null || day > latest ? day : latest
	}, null)
}

/** `[from, to]` 区间内的行（含端点，UTC 天粒度）。 */
function inWindow(rows: UsageTrendRowDto[], from: string, to: string): UsageTrendRowDto[] {
	return rows.filter((row) => {
		const day = utcDayKey(row.bucket)
		return day >= from && day <= to
	})
}

/**
 * 将每日趋势与窗口内用户合计折叠为页面数字。
 * 窗口结束于 `anchor`——传入 `latestDayOf(rows)`，使陈旧账本仍
 * 显示其最新的 `range` 天，而非空的墙上时钟窗口。
 */
export function summarize(
	rows: UsageTrendRowDto[],
	range: RangeDays,
	totals: UsageTotals,
	anchor: string,
): OverviewView {
	const bounds = dayWindow(anchor, range)
	const current = inWindow(rows, bounds.from, bounds.to)
	const previous = inWindow(rows, bounds.previousFrom, bounds.previousTo)

	const tokens = current.reduce((sum, row) => sum + row.tokens, 0)
	const calls = current.reduce((sum, row) => sum + row.calls, 0)
	const previousCalls = previous.reduce((sum, row) => sum + row.calls, 0)
	const previousTokens = previous.reduce((sum, row) => sum + row.tokens, 0)

	return {
		window: {
			days: range,
			tokens,
			calls,
			from: bounds.from,
			to: bounds.to,
			callsDelta: toDelta(calls, previousCalls),
			tokensDelta: toDelta(tokens, previousTokens),
		},
		totals,
		activeUsersDelta: totals.activeUsersCapped
			? null
			: toDelta(totals.activeUsers, totals.previousActiveUsers),
		anchor,
	}
}
