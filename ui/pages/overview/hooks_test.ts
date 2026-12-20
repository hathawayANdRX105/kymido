import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
	listUsageTrend: vi.fn(),
	listTopUsers: vi.fn(),
	errorMessage: (error: unknown) => (error instanceof Error ? error.message : String(error)),
}))

vi.mock('$api', () => mocks)

import { OverviewStore } from './hooks.svelte.js'

beforeEach(() => {
	mocks.listUsageTrend.mockReset().mockResolvedValue([])
	mocks.listTopUsers.mockReset().mockResolvedValue([])
})

describe('OverviewStore 排行窗口', () => {
	it('当前与前一窗口都同时发送 start 和 end', async () => {
		const store = new OverviewStore()
		await store.load()

		expect(mocks.listUsageTrend).toHaveBeenCalledWith(180, 'day')
		expect(mocks.listTopUsers).toHaveBeenCalledTimes(2)
		for (const [, start, end] of mocks.listTopUsers.mock.calls) {
			expect(start).toMatch(/T00:00:00(?:\.000)?Z$/)
			expect(end).toMatch(/T00:00:00(?:\.000)?Z$/)
		}
		expect(mocks.listTopUsers.mock.calls[0]![1]).not.toBe(mocks.listTopUsers.mock.calls[1]![1])
	})

	it('切换区间后重新拉取两个窗口', async () => {
		const store = new OverviewStore()
		await store.load()
		mocks.listTopUsers.mockClear()

		store.setRange(7)

		await vi.waitFor(() => expect(mocks.listTopUsers).toHaveBeenCalledTimes(2))
		expect(store.range).toBe(7)
		for (const [, start, end] of mocks.listTopUsers.mock.calls) {
			expect(start).toMatch(/T00:00:00(?:\.000)?Z$/)
			expect(end).toMatch(/T00:00:00(?:\.000)?Z$/)
		}
	})

	it('趋势失败时记录错误且不拉取排行', async () => {
		mocks.listUsageTrend.mockRejectedValueOnce(new Error('trend down'))
		const store = new OverviewStore()
		await store.load()

		expect(store.error).toBe('trend down')
		expect(store.loading).toBe(false)
		expect(mocks.listTopUsers).not.toHaveBeenCalled()
	})
})
