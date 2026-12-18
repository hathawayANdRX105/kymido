import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { listRedemptions, generateRedemptions, disableRedemption } from '$api'

const originalFetch = globalThis.fetch
let fetchMock: Mock

beforeEach(() => {
	fetchMock = vi.fn()
	globalThis.fetch = fetchMock as unknown as typeof globalThis.fetch
})

afterEach(() => {
	globalThis.fetch = originalFetch
	vi.restoreAllMocks()
})

function jsonResponse(body: unknown): Response {
	return new Response(JSON.stringify(body), {
		status: 200,
		headers: { 'content-type': 'application/json' },
	})
}

describe('兑换码传输层', () => {
	// Purpose：`listRedemptions` 必须带上
	// status/page/size 请求兑换码列表端点，并展开 `{ items, total }`。
	// Scenario：省略 status，page 1，size 100。
	// Acceptance：fetch 的 URL 是 `/api/redemption?page=1&size=100`，且
	// 函数解析为 `{ items, total }`。
	it('listRedemptions 请求 page 1 size 100 且不带 status', async () => {
		fetchMock.mockResolvedValue(jsonResponse({ items: [], total: 0 }))

		const result = await listRedemptions(null, 1, 100)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/redemption?page=1&size=100')
		expect(result).toEqual({ items: [], total: 0 })
	})

	// Purpose：给出 status 时，`listRedemptions` 必须带上 status 过滤条件。
	// Scenario：status 1（未使用）。
	// Acceptance：fetch 的 URL 包含 status=1。
	it('listRedemptions 带上 status 过滤条件', async () => {
		fetchMock.mockResolvedValue(jsonResponse({ items: [], total: 0 }))

		await listRedemptions(1, 1, 100)

		const [url] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/redemption?status=1&page=1&size=100')
	})

	// Purpose：`generateRedemptions` 必须 POST `{ quota, count }` 并返回
	// 明文兑换码（只展示一次）。
	// Scenario：50 CNY 的配额 x 500000 内部单位，count 10。
	// Acceptance：fetch 以 POST `/api/redemption` 与请求体
	// `{ quota: 25000000, count: 10 }` 被调用；解析为 codes 数组。
	it('generateRedemptions POST quota 和 count 到 /api/redemption', async () => {
		const codes = ['fx-aaaaaaaa', 'fx-bbbbbbbb']
		fetchMock.mockResolvedValue(jsonResponse({ codes }))

		// 50 CNY 展示值 -> 50 * 500_000 内部单位
		const result = await generateRedemptions(50 * 500_000, 10)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/redemption')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual({ quota: 25_000_000, count: 10 })
		expect(result).toEqual(codes)
	})

	// Purpose：`disableRedemption` 必须按 key DELETE 该兑换码。
	// Scenario：禁用一个既有的兑换码 key。
	// Acceptance：fetch 以 DELETE `/api/redemption/{key}` 被调用。
	it('disableRedemption DELETE /api/redemption/{key} 下的兑换码', async () => {
		fetchMock.mockResolvedValue(jsonResponse({}))

		await disableRedemption('red-1')

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/redemption/red-1')
		expect(init.method).toBe('DELETE')
	})
})
