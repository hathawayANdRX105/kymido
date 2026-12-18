import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import {
	fetchAffiliateOverview,
	fetchInvitees,
	fetchTopupOrders,
	fetchWallet,
	openTopup,
	redeemCode,
	type OpenTopupRequest,
	type TopupOrder,
} from './rewards.js'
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

describe('计费线协议规范', () => {
	// Purpose：通过真实的传输层接缝驱动当前的 API 载荷。
	// Scenario：四个面向自身的读取都返回规范的 Serde 固定值。
	// Acceptance：信封被展开，且不重写字段或做货币/日期换算。
	it('保留当前钱包、推荐、订单与被邀请人响应', async () => {
		const responses: Record<string, unknown> = {
			'/api/user/wallet': { wallet: billingWire.wallet },
			'/api/affiliate/overview': { overview: billingWire.affiliateOverview },
			'/api/user/topup/orders': { items: billingWire.topupOrders },
			'/api/affiliate/invitees': { items: billingWire.invitees },
		}
		fetchMock.mockImplementation(async (input: unknown) => {
			const path = String(input)
			if (!Object.hasOwn(responses, path)) throw new Error(`Unexpected billing route: ${path}`)
			return jsonResponse(responses[path])
		})

		const [wallet, overview, orders, invitees] = await Promise.all([
			fetchWallet(),
			fetchAffiliateOverview(),
			fetchTopupOrders(),
			fetchInvitees(),
		])

		expect(wallet).toEqual(billingWire.wallet)
		expect(wallet.balances[0].frozen_amount).toBe(250_000)
		expect(overview).toEqual(billingWire.affiliateOverview)
		expect(orders).toEqual(billingWire.topupOrders)
		expect(invitees).toEqual(billingWire.invitees)
		expect(orders[1].amount).toBe(250)
		expect(orders[0].created_at).toBe('2026-11-19T08:30:00Z')
		expect(invitees[0].joined_at).toBe('2026-11-18T00:00:00Z')
		expect(fetchMock.mock.calls.map(([url, init]) => [String(url), init.method]).sort()).toEqual(
			Object.keys(responses)
				.map((url) => [url, 'GET'])
				.sort(),
		)
	})

	// Purpose：短码为 null 不得移除注册邀请身份。
	// Scenario：钱包端点发出 `aff_code:null` 且没有余额行。
	// Acceptance：null 与空余额被保留，同时 UUID 对消费方仍可用。
	it('短码为 null 时仍保留钱包身份', async () => {
		fetchMock.mockResolvedValue(jsonResponse({ wallet: billingWire.walletWithoutAffCode }))

		const wallet = await fetchWallet()
		expect(wallet).toHaveProperty('aff_code', null)
		expect(wallet.balances).toEqual([])
		expect(wallet.user_key).toBe(billingWire.walletWithoutAffCode.user_key)
	})

	// Purpose：充值请求与结果共享 snake_case 的线上边界。
	// Scenario：epay 下单发送 snake_case 请求并返回一个 URL。
	// Acceptance：`user_key`/`amount` 原样发送；`order_id`/`payment_url` 保留。
	it('发送 snake_case 充值请求并保留 snake_case 结果', async () => {
		const body: OpenTopupRequest = billingWire.topupRequest
		fetchMock.mockResolvedValue(jsonResponse(billingWire.topupResult))

		const result: TopupOrder = await openTopup(body)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/user/topup/orders')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual(body)
		expect(JSON.parse(String(init.body))).not.toHaveProperty('userKey')
		expect(result).toEqual(billingWire.topupResult)
		expect(result.order_id).toBe(billingWire.topupOrders[0].key)
		expect(result.payment_url).toBe(billingWire.topupResult.payment_url)
	})

	// Purpose：区分被省略的 URL 与始终发出的可空字段。
	// Scenario：手动请求省略 provider，Serde 省略 `payment_url`。
	// Acceptance：两个被省略的字段都不会被计费 API 包装层凭空补出。
	it('手动订单保留未提供的 provider 与 payment_url', async () => {
		const body: OpenTopupRequest = billingWire.manualTopupRequest
		fetchMock.mockResolvedValue(jsonResponse(billingWire.manualTopupResult))

		const result = await openTopup(body)
		const sent = JSON.parse(String(fetchMock.mock.calls[0][1].body))

		expect(sent).toEqual(body)
		expect(sent).not.toHaveProperty('provider')
		expect(result).toEqual(billingWire.manualTopupResult)
		expect(result.order_id).toBe(billingWire.topupOrders[1].key)
		expect(result).not.toHaveProperty('payment_url')
	})

	// Purpose：success 是有意义的载荷数据，而不是旧式信封标记。
	// Scenario：兑换返回真实的裸 `{quota,success:true}` 响应。
	// Acceptance：结果保留这两个字段，计费层不做任何变通。
	it('经共享客户端保留兑换额度与 success', async () => {
		fetchMock.mockResolvedValue(jsonResponse(billingWire.redeemResult))

		const result = await redeemCode('fixture-redemption-code')
		const [url, init] = fetchMock.mock.calls[0]

		expect(String(url)).toBe('/api/user/topup')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual({ key: 'fixture-redemption-code' })
		expect(result).toEqual({ quota: 500_000, success: true })
	})

	// Purpose：失败的下单请求不得变成空的成功结果。
	// Scenario：后端返回其结构化的归属错误响应。
	// Acceptance：`openTopup` 拒绝；不合成任何订单 id 或支付 URL。
	it('充值请求失败时 reject', async () => {
		fetchMock.mockResolvedValue(
			jsonResponse({ code: 'FORBIDDEN', message: 'access forbidden' }, 403),
		)

		await expect(openTopup(billingWire.topupRequest)).rejects.toThrow()
	})
})
