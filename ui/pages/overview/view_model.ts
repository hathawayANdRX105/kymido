// 总览页视图模型——仅包含该页面特有的派生逻辑。
//
// 通用部分位于 `$helper`（按天运算、差值整形、图表配色）；
// 本模块只保留总览页独有的知识：所选区间如何
// 映射到趋势行、排行折叠，以及面向卡片的视图形状。
//
// 窗口按 UTC 天划分，与后端分桶一致（对
// `usage_logs.created_at` 执行 `date_trunc('day')`）。它们锚定到实际存在
// 账本数据的最新一天，而非墙上时钟：当账本在“现在”之前若干天就停止时，
// 墙上时钟窗口会为确实有数据的区间渲染出空图表。
// 数据实时时锚点为今天，行为完全一致。
//
// 卡片文案规则（四个指标面板遵循同一形状）：
//   第 1 行（标签）  —— 仅用缩写，绝不写时间跨度（“spend”、“requests”）；
//   末行（备注）    —— 数字所覆盖的周期（“spend over the last 30 days”）。
// 中间的徽标 + 标题是环比差值，本身
// 不携带任何绝对时间。

import type { UsageTrendRowDto } from '$api'
import { chartSeriesColor } from '$helper/chart.js'
import { toDelta, type Delta } from '$helper/format.js'
import { dayWindow, utcDayKey } from '$helper/time.js'

export type RangeDays = 7 | 30 | 90

export interface UsageTotals {
	/** 所选窗口内产生过消费的去重用户数。 */
	activeUsers: number
	/** 其前一个等长窗口内的去重用户数（差值基线）。 */
	previousActiveUsers: number
	/** 任一排行触及后端 50 行上限时为 true。 */
	activeUsersCapped: boolean
}

export interface WindowStats {
	days: RangeDays
	/** 窗口内消耗的额度（内部单位，500_000 = $1）。 */
	quota: number
	/** 窗口内的令牌量（prompt + completion）——用量卡片。 */
	tokens: number
	/** 窗口内的请求数。 */
	calls: number
	/** 窗口的首个与末个 UTC 天（`YYYY-MM-DD`）。 */
	from: string
	to: string
	quotaDelta: Delta | null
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
	/** 每个窗口的结束日：存在账本数据的最新一天。 */
	anchor: string
}

export interface TrendSeries {
	/** 每个点中的序列键；已净化，可用作 CSS 颜色变量名。 */
	key: string
	/** 模型名；未归属桶（`model_name === ''`）为空。 */
	label: string
	/** `others` 是排行的折叠尾部，并非真实模型名。 */
	kind: 'model' | 'others'
	color: string
}

export interface TrendPoint {
	date: Date
	[series: string]: number | Date
}

export interface TrendChart {
	points: TrendPoint[]
	series: TrendSeries[]
	/** 所有序列的窗口合计（内部单位）。 */
	total: number
}

const MAX_SERIES = 4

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

	const quota = current.reduce((sum, row) => sum + row.quota, 0)
	const tokens = current.reduce((sum, row) => sum + row.tokens, 0)
	const calls = current.reduce((sum, row) => sum + row.calls, 0)
	const previousQuota = previous.reduce((sum, row) => sum + row.quota, 0)
	const previousCalls = previous.reduce((sum, row) => sum + row.calls, 0)
	const previousTokens = previous.reduce((sum, row) => sum + row.tokens, 0)

	return {
		window: {
			days: range,
			quota,
			tokens,
			calls,
			from: bounds.from,
			to: bounds.to,
			quotaDelta: toDelta(quota, previousQuota),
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

/**
 * 每日堆叠面积数据：窗口内按额度排行的模型，头部保留为
 * 独立序列，尾部折叠为一个余量序列。窗口内每一天都会
 * 输出（补零），使堆叠面积保持连续。
 */
export function buildTrend(
	rows: UsageTrendRowDto[],
	range: RangeDays,
	anchor: string,
	maxSeries = MAX_SERIES,
): TrendChart {
	const bounds = dayWindow(anchor, range)
	const windowRows = inWindow(rows, bounds.from, bounds.to)

	// 窗口内的模型排行；未归属行（`model_name === ''`）
	// 保留独立分桶，使图表合计与卡片合计一致。
	const byModel = new Map<string, number>()
	for (const row of windowRows) {
		byModel.set(row.model_name, (byModel.get(row.model_name) ?? 0) + row.quota)
	}
	const ranked = [...byModel.entries()].sort((a, b) => b[1] - a[1])
	const head = ranked.slice(0, Math.max(1, maxSeries - 1)).map(([name]) => name)
	const hasRemainder = ranked.length > head.length

	const series: TrendSeries[] = head.map((label, index) => ({
		key: `s${index}`,
		label,
		kind: 'model',
		color: chartSeriesColor(index),
	}))
	if (hasRemainder) {
		series.push({
			key: `s${head.length}`,
			label: '',
			kind: 'others',
			color: chartSeriesColor(head.length),
		})
	}

	// 天 + 模型 → 序列键，使逐日填充只需一次遍历。
	const keyOf = new Map<string, string>()
	head.forEach((label, index) => keyOf.set(label, `s${index}`))
	const remainderKey = `s${head.length}`

	const points: TrendPoint[] = []
	const anchorMs = new Date(`${anchor}T00:00:00Z`).getTime()
	for (let offset = 0; offset < range; offset += 1) {
		const date = new Date(anchorMs - (range - 1 - offset) * 86_400_000)
		const point: TrendPoint = { date }
		for (const item of series) point[item.key] = 0
		points.push(point)
	}
	const pointOf = new Map(points.map((point) => [utcDayKey(point.date), point]))

	let total = 0
	for (const row of windowRows) {
		const point = pointOf.get(utcDayKey(row.bucket))
		if (!point) continue
		const key = keyOf.get(row.model_name) ?? remainderKey
		point[key] = (point[key] as number) + row.quota
		total += row.quota
	}

	return { points, series, total }
}
