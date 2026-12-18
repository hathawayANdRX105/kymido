import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import {
	clearSession,
	createUser,
	deleteSubscription,
	disableRedemption,
	fetchTopupOrders,
	fetchWallet,
	generateRedemptions,
	listCurrencies,
	listRedemptions,
	listSubscriptions,
	listUsers,
	manageUser,
	openTopup,
	redeemCode,
	upsertCurrency,
	upsertSubscription,
	storeSessionTokens,
} from '$api'
import { MemoryStorage, MemoryWindow, jsonResponse } from '../../tests/browser-storage.js'

let browser: MemoryWindow
let fetchMock: Mock<typeof fetch>

beforeEach(() => {
	browser = new MemoryWindow()
	browser.localStorage = new FailingStorage()
	vi.stubGlobal('window', browser)
	clearSession()
	storeSessionTokens('fake-local-access', 'fake-local-refresh', 'session')
	fetchMock = vi
		.fn<typeof fetch>()
		.mockResolvedValue(jsonResponse({ message: 'route missing' }, 404))
	vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
	clearSession()
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

class FailingStorage extends MemoryStorage {
	fail = false
	override setItem(key: string, value: string): void {
		if (this.fail) throw new Error('quota exceeded')
		super.setItem(key, value)
	}
}

function storageText(): string {
	const text: string[] = []
	for (let index = 0; index < browser.localStorage.length; index += 1) {
		text.push(browser.localStorage.getItem(browser.localStorage.key(index)!) ?? '')
	}
	return text.join('\n')
}

describe('本地用户回退', () => {
	it('对持久化的本地目录分页与搜索', async () => {
		expect((await listUsers(null, 1, 2)).map((row) => row.username)).toEqual([
			'admin_dev',
			'demo_user',
		])
		expect((await listUsers(null, 2, 2)).map((row) => row.username)).toEqual(['alice', 'bob'])
		expect((await listUsers('ALI', 1, 10)).map((row) => row.username)).toEqual(['alice'])
	})

	it('在考虑本地创建之前拒绝重复用户名', async () => {
		await expect(
			createUser({ username: 'alice', password: 'secret', email: 'alice@example.test' }),
		).rejects.toMatchObject({
			status: 409,
		})
	})

	it('显式拒绝本地账号而不存储不可用的密码', async () => {
		await expect(
			createUser({
				username: 'new-user',
				password: 'secret-password',
				email: 'new-user@example.test',
			}),
		).rejects.toMatchObject({ status: 501 })
		expect(storageText()).not.toContain('secret-password')
		expect(await listUsers('new-user', 1, 10)).toEqual([])
	})

	it('持久化有效的管理操作并拒绝非法的额度取值', async () => {
		const disabled = await manageUser({
			key: 'local-user-1',
			action: 'disable',
		})
		expect(disabled.status).toBe(2)
		expect((await listUsers(null, 1, 100)).find((row) => row.key === 'local-user-1')?.status).toBe(
			2,
		)

		await expect(
			manageUser({ key: 'local-user-1', action: 'adjust_quota', value: '-1' }),
		).rejects.toMatchObject({ status: 422 })
		expect((await listUsers(null, 1, 100)).find((row) => row.key === 'local-user-1')?.quota).toBe(
			5_000_000,
		)
	})

	it('不把 reset_password 报告为成功的本地操作', async () => {
		await expect(
			manageUser({
				key: 'local-user-1',
				action: 'reset_password',
				value: 'new-secret',
			}),
		).rejects.toMatchObject({ status: 501 })
		expect(storageText()).not.toContain('new-secret')
	})
})

describe('本地订阅回退', () => {
	const request = {
		name: '人民币套餐',
		price: '9.90',
		currency: 'CNY',
		duration_days: 30,
		quota: 12.5,
		max_purchases: 2,
		enabled: true,
	}

	it('按名称 upsert，不产生重复也不强制 USD 货币', async () => {
		const created = await upsertSubscription(request)
		expect(created).toMatchObject({
			name: request.name,
			currency: 'CNY',
			currency_price: 9.9,
			quota: 12.5,
		})
		expect((await listSubscriptions()).filter((row) => row.name === request.name)).toHaveLength(1)

		const updated = await upsertSubscription({
			...request,
			price: '19.90',
			currency: 'CNY',
			duration_days: 60,
			quota: 25,
		})
		expect(updated.key).toBe(created.key)
		expect(updated.id).toBe(created.id)
		expect(updated.created_at).toBe(created.created_at)
		expect(updated).toMatchObject({
			currency: 'CNY',
			price: 19.9,
			currency_price: 19.9,
			period_val: 60,
			quota: 25,
		})
		expect((await listSubscriptions()).filter((row) => row.name === request.name)).toHaveLength(1)
		expect(await listSubscriptions()).toHaveLength(3)
	})

	it('后续 upsert 保留显式更改过的货币', async () => {
		const created = await upsertSubscription(request)
		const updated = await upsertSubscription({
			...request,
			currency: 'EUR',
			price: '11.00',
		})
		expect(updated.key).toBe(created.key)
		expect(updated.currency).toBe('EUR')
	})

	it('拒绝非法取值与不存在的删除，而不报告成功', async () => {
		await expect(upsertSubscription({ ...request, duration_days: -1 })).rejects.toMatchObject({
			status: 422,
		})
		await expect(upsertSubscription({ ...request, currency: '' })).rejects.toMatchObject({
			status: 422,
		})
		await expect(deleteSubscription('missing-plan')).rejects.toMatchObject({
			status: 404,
		})
	})

	it('暴露持久化失败而非返回提交的套餐', async () => {
		;(browser.localStorage as FailingStorage).fail = true
		await expect(upsertSubscription(request)).rejects.toMatchObject({
			kind: 'transport',
		})
	})
})

describe('本地汇率不变量', () => {
	it('以 USD 作为 internal_rate=1 的基础货币', async () => {
		const rows = await listCurrencies()
		expect(rows.find((row) => row.code === 'USD')).toMatchObject({
			internal_rate: 1,
			kind: 'points',
		})
		expect(rows.find((row) => row.code === 'CNY')).toMatchObject({
			internal_rate: 7.2,
		})
	})

	it('持久化非 USD 汇率并拒绝修改 USD 基础汇率', async () => {
		const rows = await listCurrencies()
		const cny = {
			...rows.find((row) => row.code === 'CNY')!,
			internal_rate: 7.5,
		}
		expect(await upsertCurrency(cny)).toMatchObject({
			code: 'CNY',
			internal_rate: 7.5,
		})
		expect((await listCurrencies()).find((row) => row.code === 'CNY')?.internal_rate).toBe(7.5)

		const usd = rows.find((row) => row.code === 'USD')!
		await expect(upsertCurrency({ ...usd, internal_rate: 2 })).rejects.toMatchObject({
			status: 422,
		})
		expect((await listCurrencies()).find((row) => row.code === 'USD')?.internal_rate).toBe(1)
	})

	it('拒绝为零、非有限与 precision 非法的汇率', async () => {
		const usd = (await listCurrencies()).find((row) => row.code === 'USD')!
		for (const internal_rate of [0, -1, Number.NaN, Number.POSITIVE_INFINITY]) {
			await expect(upsertCurrency({ ...usd, internal_rate })).rejects.toMatchObject({ status: 422 })
		}
		await expect(upsertCurrency({ ...usd, precision: 1.5 })).rejects.toMatchObject({ status: 422 })
	})
})

describe('本地奖励与兑换码账本', () => {
	it('待支付订单不入账且兑换码只入账一次', async () => {
		const order = await openTopup({
			user_key: 'local-user',
			currency: 'USD',
			amount: 5,
		})
		expect(order.order_id).toBeTruthy()
		expect((await fetchWallet()).available_i64).toBe(0)
		expect((await fetchTopupOrders()).find((row) => row.key === order.order_id)?.state).toBe(
			'pending',
		)

		const [code] = await generateRedemptions(500_000, 1)
		expect(code).toMatch(/^fx-/)
		expect(await redeemCode(code)).toEqual({ quota: 500_000, success: true })

		const wallet = await fetchWallet()
		expect(wallet.available_i64).toBe(500_000)
		expect(wallet.balances.find((row) => row.currency_code === 'USD')?.amount).toBe(1)
		expect((await fetchTopupOrders()).find((row) => row.key === order.order_id)?.state).toBe(
			'pending',
		)

		await expect(redeemCode(code)).rejects.toMatchObject({ status: 409 })
		expect((await fetchWallet()).available_i64).toBe(500_000)

		const redeemed = await listRedemptions(2, 1, 100)
		expect(
			redeemed.items.find((row) => row.code_preview === code.slice(0, 7) + '****' + code.slice(-4))
				?.redeemed_by,
		).toBe('local-user')
		expect(JSON.stringify(redeemed.items)).not.toContain(code)
	})

	it('拒绝未知与已禁用的兑换码且不改变钱包', async () => {
		await expect(redeemCode('unknown-code')).rejects.toMatchObject({
			status: 409,
		})
		const [code] = await generateRedemptions(100_000, 1)
		const rows = await listRedemptions(null, 1, 100)
		const row = rows.items.find(
			(item) => item.code_preview === code.slice(0, 7) + '****' + code.slice(-4),
		)!
		await disableRedemption(row.key)
		await expect(redeemCode(code)).rejects.toMatchObject({ status: 409 })
		expect((await fetchWallet()).available_i64).toBe(0)
	})

	it('把后端返回的 success:false 视为兑换失败', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ quota: 0, success: false }))
		await expect(redeemCode('not-accepted')).rejects.toMatchObject({
			status: 409,
		})
	})

	it('原子钱包写入失败时不消耗兑换码', async () => {
		const [code] = await generateRedemptions(500_000, 1)
		;(browser.localStorage as FailingStorage).fail = true

		await expect(redeemCode(code)).rejects.toMatchObject({ kind: 'transport' })
		expect((await fetchWallet()).available_i64).toBe(0)
		const rows = await listRedemptions(null, 1, 100)
		expect(
			rows.items.find((item) => item.code_preview === code.slice(0, 7) + '****' + code.slice(-4))
				?.status,
		).toBe(1)
	})

	it('拒绝非法的充值输入与兑换批量边界', async () => {
		await expect(openTopup({ user_key: 'u', currency: '', amount: 1 })).rejects.toMatchObject({
			status: 422,
		})
		await expect(openTopup({ user_key: 'u', currency: 'USD', amount: 0 })).rejects.toMatchObject({
			status: 422,
		})
		await expect(generateRedemptions(0, 1)).rejects.toMatchObject({
			status: 422,
		})
		await expect(generateRedemptions(1, 101)).rejects.toMatchObject({
			status: 422,
		})
		expect(await fetchTopupOrders()).toEqual([])
	})
})
