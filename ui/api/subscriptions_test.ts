import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import {
	listSubscriptions,
	upsertSubscription,
	deleteSubscription,
	type SubscriptionUpsertRequest,
	type SubscriptionView,
} from '$api'
import billingWire from '../../tests/fixtures/billing-wire.json'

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

function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' },
	})
}

describe('订阅传输层', () => {
	// Purpose：`listSubscriptions` 必须拉取套餐列表并展开 items。
	// Scenario：后端在 `{ items: [...], total }` 中返回完整的 Serde 视图。
	// Acceptance：fetch 以 GET `/api/subscriptions` 被调用，并解析为
	// items 数组，同时保留 `period_val` 与显式可空的字段。
	it('listSubscriptions 请求 /api/subscriptions 并返回 items', async () => {
		const items: SubscriptionView[] = [billingWire.subscription, billingWire.subscriptionNulls]
		fetchMock.mockResolvedValue(jsonResponse({ items, total: items.length }))

		const result = await listSubscriptions()

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/subscriptions')
		expect(init.method).toBe('GET')
		expect(result).toEqual(items)
		expect(result[0].period_val).toBe(30)
		expect(result[0]).not.toHaveProperty('duration_days')
		expect(result[1]).toHaveProperty('period_val', null)
		expect(result[1]).toHaveProperty('enabled', null)
	})

	// Purpose：`upsertSubscription` 必须 POST 该套餐；upsert 以名称匹配，因此
	// 重复的名称会更新既有行。
	// Scenario：创建一个 price 为 NUMERICS 字符串的新套餐。
	// Acceptance：fetch 以 POST `/api/subscriptions` 与请求体被调用；
	// 解析为回显的 `SubscriptionView`。
	it('upsertSubscription POST 套餐到 /api/subscriptions', async () => {
		const created: SubscriptionView = billingWire.subscription
		fetchMock.mockResolvedValue(jsonResponse({ subscription: created }))

		const result = await upsertSubscription(billingWire.subscriptionRequest)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/subscriptions')
		expect(init.method).toBe('POST')
		const body = JSON.parse(String(init.body))
		expect(body).toEqual(billingWire.subscriptionRequest)
		expect(body.price).toBe('9.90')
		expect(body.duration_days).toBe(30)
		expect(body.quota).toBe(12.5)
		expect(body).not.toHaveProperty('period_val')
		expect(result).toEqual(created)
	})

	// Purpose：Serde 的 Option 写入字段必须保留显式的 null 值。
	// Scenario：一个有效的 upsert 请求带有 null 的可选设置与零配额。
	// Acceptance：传输层保留 null、字符串 price 与未缩放的 quota。
	it('保留可空的订阅写入字段', async () => {
		const body: SubscriptionUpsertRequest = billingWire.subscriptionRequestWithNulls
		const created: SubscriptionView = {
			...billingWire.subscription,
			name: body.name,
			price: 0,
			currency: body.currency,
			quota: body.quota,
			period_val: body.duration_days,
			max_per_user: null,
		}
		fetchMock.mockResolvedValue(jsonResponse({ subscription: created }))

		expect(await upsertSubscription(body)).toEqual(created)
		expect(JSON.parse(String(fetchMock.mock.calls[0][1].body))).toEqual(body)
	})

	// Purpose：`deleteSubscription` 必须按 key DELETE 该套餐。
	// Scenario：删除一个既有的套餐 key。
	// Acceptance：fetch 以 DELETE `/api/subscriptions/{key}` 被调用。
	it('deleteSubscription DELETE /api/subscriptions/{key} 下的订阅', async () => {
		fetchMock.mockResolvedValue(jsonResponse({ success: true }))

		const result = await deleteSubscription(billingWire.subscription.key)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe(`/api/subscriptions/${billingWire.subscription.key}`)
		expect(init.method).toBe('DELETE')
		expect(result).toEqual({ success: true })
	})

	// Purpose：授权错误不得伪装成空的套餐列表。
	// Scenario：后端以结构化的 403 请求体拒绝列表请求。
	// Acceptance：`listSubscriptions` 拒绝，而不是返回默认 items。
	it('订阅列表请求失败时 reject', async () => {
		fetchMock.mockResolvedValue(
			jsonResponse({ code: 'FORBIDDEN', message: 'access forbidden' }, 403),
		)

		await expect(listSubscriptions()).rejects.toThrow()
	})
})
