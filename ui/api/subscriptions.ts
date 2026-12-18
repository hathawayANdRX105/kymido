// 订阅端点 — /api/subscriptions 方案列表、upsert 与删除。
//
// GET /api/subscriptions 返回 ItemsDto<SubscriptionView>（按 sort_order 排序）。
// POST /api/subscriptions 按名称 upsert 一个方案，并回显 {subscription: SubscriptionView}。
// DELETE /api/subscriptions/{key} 删除一个。

import { api, ApiError } from './client.js'
import { localCollection, onMissingRoute } from './local_data.js'
import type { GrantView } from './grants.js'

/** 后端返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** 订阅方案视图：Serde 会发出每个可空字段，外加必填的定位字段。 */
export interface SubscriptionView {
	key: string
	name: string
	id: number | null
	description: string | null
	price: number | null
	currency: string
	currency_price: number | null
	payment_method: string | null
	/** 关联商品：非空时购买发放该商品的权益。 */
	product_key?: string | null
	/** 售卖形态：one_time 买断 / recurring 周期。 */
	selling_form: string
	period_val: number | null
	period_unit: string | null
	reset_cycle: string | null
	priority: number | null
	enabled: boolean | null
	allow_redeem: boolean | null
	allow_wallet: boolean | null
	max_per_user: number | null
	sort_order: number | null
	stripe_price_id: string | null
	creem_product_id: string | null
	waffo_product_id: string | null
	quota: number | null
	created_at: string
	updated_at: string
}

/** POST /api/subscriptions — 按名称创建或更新方案。price 是 NUMERICS 语义的字符串。 */
export interface SubscriptionUpsertRequest {
	name: string
	price: string
	currency: string
	duration_days: number
	quota: number
	product_key?: string | null
	selling_form?: 'one_time' | 'recurring'
	max_purchases?: number | null
	enabled?: boolean | null
}

function plan(
	key: string,
	name: string,
	price: number,
	days: number,
	sortOrder: number,
	currency = 'USD',
): SubscriptionView {
	return {
		key,
		name,
		id: sortOrder,
		description: `${name}套餐`,
		price,
		currency,
		currency_price: price,
		payment_method: null,
		product_key: null,
		selling_form: 'recurring',
		period_val: days,
		period_unit: 'day',
		reset_cycle: 'monthly',
		priority: sortOrder,
		enabled: true,
		allow_redeem: true,
		allow_wallet: true,
		max_per_user: 1,
		sort_order: sortOrder,
		stripe_price_id: null,
		creem_product_id: null,
		waffo_product_id: null,
		quota: days * 100000,
		created_at: '2026-11-20T00:00:00Z',
		updated_at: '2026-11-20T00:00:00Z',
	}
}

const localSubscriptions = localCollection<SubscriptionView>('subscriptions', () => [
	plan('plan-basic', '基础版', 9.9, 30, 1),
	plan('plan-pro', '专业版', 29.9, 30, 2),
])

export async function listSubscriptions(): Promise<SubscriptionView[]> {
	return onMissingRoute(
		api.get<ItemsDto<SubscriptionView>>('/api/subscriptions').then((page) => page.items ?? []),
		() => localSubscriptions.all(),
	)
}

export async function upsertSubscription(
	body: SubscriptionUpsertRequest,
): Promise<SubscriptionView> {
	return onMissingRoute(
		api
			.post<{ subscription: SubscriptionView }>('/api/subscriptions', body)
			.then((resp) => resp.subscription),
		() => {
			const name = body.name.trim()
			const currency = body.currency.trim().toUpperCase()
			const priceText = body.price.trim()
			const price = Number(priceText)
			if (!name || !priceText || !Number.isFinite(price) || price < 0) {
				throw new ApiError(
					'http',
					'Subscription name and a non-negative finite price are required.',
					422,
				)
			}
			if (!/^[A-Z][A-Z0-9_]{0,15}$/.test(currency)) {
				throw new ApiError(
					'http',
					'Subscription currency must be a nonempty currency or points code.',
					422,
				)
			}
			if (!Number.isSafeInteger(body.duration_days) || body.duration_days < 0) {
				throw new ApiError(
					'http',
					'Subscription duration_days must be a non-negative integer.',
					422,
				)
			}
			if (!Number.isFinite(body.quota) || body.quota < 0) {
				throw new ApiError('http', 'Subscription quota must be finite and non-negative.', 422)
			}
			if (
				body.max_purchases != null &&
				(!Number.isSafeInteger(body.max_purchases) || body.max_purchases < 0)
			) {
				throw new ApiError(
					'http',
					'Subscription max_purchases must be a non-negative integer or null.',
					422,
				)
			}
			const existing = localSubscriptions.all().find((row) => row.name === name)
			const now = new Date().toISOString()
			const sortOrder = existing?.sort_order ?? localSubscriptions.all().length + 1
			const next: SubscriptionView = {
				...plan(
					existing?.key ?? `plan-${crypto.randomUUID()}`,
					name,
					price,
					body.duration_days,
					sortOrder,
					currency,
				),
				...existing,
				name,
				price,
				currency,
				currency_price: price,
				quota: body.quota,
				period_val: body.duration_days,
				product_key: body.product_key?.trim() || null,
				selling_form: body.selling_form ?? 'recurring',
				max_per_user: body.max_purchases ?? null,
				enabled: body.enabled ?? true,
				sort_order: sortOrder,
				created_at: existing?.created_at ?? now,
				updated_at: now,
			}
			return localSubscriptions.upsertWhere(next, (row) => row.name === name)
		},
	)
}

export function deleteSubscription(key: string): Promise<unknown> {
	return onMissingRoute(api.delete(`/api/subscriptions/${key}`), () => {
		if (!localSubscriptions.remove(key)) throw new ApiError('http', 'Subscription not found.', 404)
		return { ok: true }
	})
}

/** POST /api/subscriptions/{key}/purchase —— 购买方案，返回发放的权益与订单号。 */
export interface PurchaseResult {
	grant: GrantView
	order_id: string
}

/** 购买报价：真实接口，失败直接抛出（本地假数据不支持扣款发货）。 */
export function purchaseSubscription(key: string): Promise<PurchaseResult> {
	return api.post<PurchaseResult>(`/api/subscriptions/${encodeURIComponent(key)}/purchase`)
}
