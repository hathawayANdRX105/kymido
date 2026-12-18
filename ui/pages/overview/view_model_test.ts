import { describe, expect, it } from 'vitest'
import type { UsageTrendRowDto } from '$api'
import { buildTrend, latestDayOf, summarize } from './view_model.js'

// 固定锚点以保证窗口是确定的：每个窗口都结束于最新的账本日，
// 这里即 2026-11-02（而不是"今天"）。
const ANCHOR = '2026-11-02'
const TOTALS = { activeUsers: 3, previousActiveUsers: 2, activeUsersCapped: false }

function row(
	day: string,
	modelName: string,
	quota: number,
	calls = 1,
	tokens = 0,
): UsageTrendRowDto {
	return {
		bucket: `${day}T00:00:00Z`,
		model_name: modelName,
		quota,
		calls,
		tokens,
		latency_ms: 0,
		first_token_ms: 0,
		ft_calls: 0,
		prompt_tokens: 0,
		completion_tokens: 0,
		cached_tokens: 0,
		cache_creation_tokens: 0,
	}
}

describe('latestDayOf 最新账本日', () => {
	// Purpose：窗口锚定到最新的账本日，而不是墙上时钟。
	// Scenario：行横跨数天，而最新的不在数组末尾。
	// Acceptance：与行顺序无关，最大的时间桶日胜出。
	it('返回最新的时间桶日期', () => {
		expect(latestDayOf([row('2026-10-30', 'm', 1), row('2026-11-02', 'm', 1)])).toBe('2026-11-02')
		expect(latestDayOf([])).toBeNull()
	})
})

describe('summarize 总览汇总', () => {
	// Purpose：窗口与环比基线窗口必须恰好覆盖预期的 UTC 日期，
	// 且不多不少，并以锚点结束。
	// Scenario：7 天范围，包含等同于今天的行（锚点日）、
	// 前一天，以及上一个 7 天窗口内的一行。
	// Acceptance：只有当前窗口计入总量；基线用于增量；
	// 全时总量原样透传。
	it('把当前窗口与上一周期基线窗口分开', () => {
		const rows = [
			row('2026-11-02', 'm', 500_000, 2, 1200),
			row('2026-11-01', 'm', 500_000, 3, 800),
			row('2026-10-25', 'm', 250_000, 5, 300),
			// 两个窗口之外：一年前的行不得泄漏进任一求和。
			row('2025-11-02', 'm', 9_999_999, 99, 9_999_999),
		]

		const view = summarize(rows, 7, TOTALS, ANCHOR)

		expect(view.window.from).toBe('2026-10-27')
		expect(view.window.to).toBe('2026-11-02')
		expect(view.window.quota).toBe(1_000_000)
		expect(view.window.calls).toBe(5)
		// 上一个窗口 2026-10-20..2026-10-26 涵盖 2026-10-25 这一行。
		expect(view.window.quotaDelta).toEqual({ text: '+300.0%', direction: 'up' })
		// 窗口 token 量只累加当前窗口内的行。
		expect(view.window.tokens).toBe(2000)
		expect(view.totals).toBe(TOTALS)
		expect(view.anchor).toBe('2026-11-02')
	})

	// Purpose：没有基线时环比增量无从定义。
	// Scenario：上一个窗口为空，当前窗口不为空。
	// Acceptance：增量为 null（卡片渲染"无基线"那一行），
	// 而不是凭空给出 +100%。
	it('基线窗口为空时不报告增量', () => {
		const view = summarize([row('2026-11-02', 'm', 500_000)], 7, TOTALS, ANCHOR)
		expect(view.window.quotaDelta).toBeNull()
		expect(view.window.callsDelta).toBeNull()
	})

	// Purpose：空账本也必须产出可渲染的视图。
	// Scenario：完全没有行。
	// Acceptance：窗口总量为零，锚点原样透传。
	it('为空白账本渲染零值', () => {
		const view = summarize([], 30, TOTALS, ANCHOR)
		expect(view.window.quota).toBe(0)
		expect(view.window.calls).toBe(0)
		expect(view.anchor).toBe(ANCHOR)
	})
})

describe('buildTrend 趋势序列', () => {
	// Purpose：图表把排名头部保留为各自的序列，把尾部折叠成
	// 一个其余序列，且不丢失任何消费。
	// Scenario：7 天窗口内有四个模型，`maxSeries` 为 4（3 个头部 + 其余）。
	// Acceptance：4 个序列，三个最大的模型被具名，其余位于最后，
	// 且各序列总量之和等于窗口总量。
	it('保留头部序列并把尾部折叠成其余序列', () => {
		const rows = [
			row('2026-11-02', 'a', 4_000_000),
			row('2026-11-02', 'b', 3_000_000),
			row('2026-11-02', 'c', 2_000_000),
			row('2026-11-01', 'd', 1_000_000),
		]

		const chart = buildTrend(rows, 7, ANCHOR)

		expect(chart.series.map((item) => item.label)).toEqual(['a', 'b', 'c', ''])
		expect(chart.series.at(-1)?.kind).toBe('others')
		expect(chart.total).toBe(10_000_000)

		const sums = chart.series.map((item) =>
			chart.points.reduce((sum, point) => sum + (point[item.key] as number), 0),
		)
		expect(sums.reduce((sum, value) => sum + value, 0)).toBe(chart.total)
	})

	// Purpose：堆叠面积图需要窗口内每一天都有一个数据点，
	// 哪怕账本在某天没有行。
	// Scenario：7 天窗口，但只有一天有数据。
	// Acceptance：7 个点，最早在前，每个序列都存在且补零。
	it('为窗口内的每一天发出零填充的数据点', () => {
		const chart = buildTrend([row('2026-10-31', 'a', 500_000)], 7, ANCHOR)

		expect(chart.points).toHaveLength(7)
		expect(chart.points[0].date.toISOString().slice(0, 10)).toBe('2026-10-27')
		expect(chart.points.at(-1)?.date.toISOString().slice(0, 10)).toBe('2026-11-02')
		for (const point of chart.points) {
			for (const item of chart.series) expect(typeof point[item.key]).toBe('number')
		}
	})

	// Purpose：模型增多时调色板必须保持有限。
	// Scenario：窗口内有六个模型，头部取三个。
	// Acceptance：仍为四个序列（三个头部 + 其余）；颜色是主题
	// token 混色，而不是硬编码字面量。
	it('把任意数量的额外模型折叠进其余序列', () => {
		const rows = ['a', 'b', 'c', 'd', 'e', 'f'].map((name, index) =>
			row('2026-11-02', name, 1_000_000 - index * 1000),
		)

		const chart = buildTrend(rows, 7, ANCHOR)

		expect(chart.series).toHaveLength(4)
		expect(chart.series.every((item) => item.color.startsWith('color-mix('))).toBe(true)
	})
})
