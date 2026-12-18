import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { listCurrencies, upsertCurrency, type CurrencyView } from '$api'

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

describe('汇率传输层', () => {
	// Purpose：listCurrencies 必须请求货币列表端点，并把
	// ItemsDto 信封解包为 CurrencyView 数组。
	// Scenario：后端返回 { items: [...] }。
	// Acceptance：fetch 以 GET /api/currency 调用，函数
	// resolve 到 items。
	it('listCurrencies 请求 /api/currency 并返回 items', async () => {
		const items: CurrencyView[] = [
			{
				code: 'USD',
				name: 'US Dollar',
				internal_rate: 1,
				enabled: true,
				remark: '',
				symbol: '$',
				kind: 'fiat',
				precision: 2,
			},
		]
		fetchMock.mockResolvedValue(jsonResponse({ items }))

		const result = await listCurrencies()

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/currency')
		expect(init.method).toBe('GET')
		expect(result).toEqual(items)
	})

	// Purpose：upsertCurrency 必须以完整 CurrencyView 作为 upsert
	// 请求体 POST；code 是主键，因此已存在的行会被覆盖。
	// Scenario：更新一个已存在的法币。
	// Acceptance：fetch 以 POST /api/currency 调用，货币
	// 对象作为 JSON 请求体；函数 resolve 到回显的 CurrencyView。
	it('upsertCurrency POST 汇率到 /api/currency', async () => {
		const updated: CurrencyView = {
			code: 'USD',
			name: 'US Dollar',
			internal_rate: 1,
			enabled: true,
			remark: '',
			symbol: '$',
			kind: 'fiat',
			precision: 2,
		}
		fetchMock.mockResolvedValue(jsonResponse({ currency: updated }))

		const result = await upsertCurrency(updated)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/currency')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual(updated)
		expect(result).toEqual(updated)
	})

	// Purpose：传输层失败必须以 ApiError 的形式暴露。
	// Scenario：底层 fetch 直接 reject。
	// Acceptance：`upsertCurrency` 向上抛出该 reject。
	it('请求失败时 reject', async () => {
		fetchMock.mockRejectedValue(new Error('network down'))

		await expect(
			upsertCurrency({
				code: 'X',
				name: 'X',
				internal_rate: 1,
				enabled: true,
				remark: '',
				symbol: '',
				kind: 'points',
				precision: 0,
			}),
		).rejects.toThrow()
	})
})
