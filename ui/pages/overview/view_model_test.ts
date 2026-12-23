import { describe, expect, it } from 'vitest'
import type { UsageTrendRowDto } from '$api'
import { latestDayOf, summarize } from './view_model.js'

// 固定锚点以保证窗口是确定的：每个窗口都结束于最新的账本日，
// 这里即 2026-11-02（而不是"今天"）。
const ANCHOR = '2026-11-02'
const TOTALS = { activeUsers: 3, previousActiveUsers: 2, activeUsersCapped: false }

function row(day: string, modelName: string, calls = 1, tokens = 0): UsageTrendRowDto {
	return {
		bucket: `${day}T00:00:00Z`,
		model_name: modelName,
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
		expect(latestDayOf([row('2026-10-30', 'm'), row('2026-11-02', 'm')])).toBe('2026-11-02')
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
			row('2026-11-02', 'm', 2, 1200),
			row('2026-11-01', 'm', 3, 800),
			row('2026-10-25', 'm', 5, 300),
			// 两个窗口之外：一年前的行不得泄漏进任一求和。
			row('2025-11-02', 'm', 99, 9_999_999),
		]

		const view = summarize(rows, 7, TOTALS, ANCHOR)

		expect(view.window.from).toBe('2026-10-27')
		expect(view.window.to).toBe('2026-11-02')
		expect(view.window.calls).toBe(5)
		// 上一个窗口 2026-10-20..2026-10-26 涵盖 2026-10-25 这一行。
		expect(view.window.callsDelta).toEqual({ text: '+0.0%', direction: 'up' })
		// 窗口 token 量只累加当前窗口内的行。
		expect(view.window.tokens).toBe(2000)
		expect(view.window.tokensDelta).toEqual({ text: '+566.7%', direction: 'up' })
		expect(view.totals).toBe(TOTALS)
		expect(view.anchor).toBe('2026-11-02')
	})

	// Purpose：没有基线时环比增量无从定义。
	// Scenario：上一个窗口为空，当前窗口不为空。
	// Acceptance：增量为 null（卡片渲染"无基线"那一行），
	// 而不是凭空给出 +100%。
	it('基线窗口为空时不报告增量', () => {
		const view = summarize([row('2026-11-02', 'm')], 7, TOTALS, ANCHOR)
		expect(view.window.callsDelta).toBeNull()
		expect(view.window.tokensDelta).toBeNull()
	})

	// Purpose：空账本也必须产出可渲染的视图。
	// Scenario：完全没有行。
	// Acceptance：窗口总量为零，锚点原样透传。
	it('为空白账本渲染零值', () => {
		const view = summarize([], 30, TOTALS, ANCHOR)
		expect(view.window.calls).toBe(0)
		expect(view.window.tokens).toBe(0)
		expect(view.anchor).toBe(ANCHOR)
	})
})
