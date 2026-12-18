// 奖励相关接口 —— 钱包、邀请统计、充值订单与被邀请人。
// 本地兜底实现与兑换码共用同一套原子账本。

import { api, ApiError } from './client.js'
import { onMissingRoute } from './local_data.js'
import {
	readLocalRewardsLedger,
	redeemLocalRedemption,
	updateLocalRewardsLedger,
} from './local_rewards_state.js'

/** 余额与冻结金额都是货币单位，不是内部额度的累加量。 */
export interface UserBalanceDto {
	currency_code: string
	amount: number
	symbol: string
	frozen_amount: number
}

export interface WalletView {
	user_key: string
	aff_code: string | null
	balances: UserBalanceDto[]
	available_i64: number
}

export interface AffiliateOverviewView {
	user_key: string
	invite_count: number
	total_reward: number
}

export interface TopupOrderView {
	key: string
	currency: string
	amount: number
	state: string
	provider: string
	created_at: string
}

export interface InviteeView {
	user_key: string
	name: string
	joined_at: string
	reward: number
}

export interface OpenTopupRequest {
	user_key: string
	currency: string
	amount: number
	provider?: string
}

/** 手动创建订单时不返回 payment_url。 */
export interface TopupOrder {
	order_id: string
	payment_url?: string
}

export interface RedeemResult {
	quota: number
	success: boolean
}

/** GET /api/user/wallet —— 响应体是裸的 `{"wallet": {...}}`。 */
export async function fetchWallet(): Promise<WalletView> {
	return onMissingRoute(
		api.get<{ wallet: WalletView }>('/api/user/wallet').then((res) => res.wallet),
		() => readLocalRewardsLedger().wallet,
	)
}

/** GET /api/affiliate/overview —— 响应体是裸的 `{"overview": {...}}`。 */
export async function fetchAffiliateOverview(): Promise<AffiliateOverviewView> {
	return onMissingRoute(
		api
			.get<{ overview: AffiliateOverviewView }>('/api/affiliate/overview')
			.then((res) => res.overview),
		() => readLocalRewardsLedger().overview,
	)
}

/** POST /api/user/topup —— 兑换充值码；响应体是裸的 `{quota, success}`。 */
export async function redeemCode(key: string): Promise<RedeemResult> {
	if (!key.trim()) throw new ApiError('http', 'Redemption code is required.', 422)
	const result = await onMissingRoute(api.post<RedeemResult>('/api/user/topup', { key }), () =>
		redeemLocalRedemption(key),
	)
	if (
		!result ||
		typeof result.success !== 'boolean' ||
		typeof result.quota !== 'number' ||
		!Number.isFinite(result.quota) ||
		result.quota < 0
	) {
		throw new ApiError('decode', 'Redemption response is malformed.')
	}
	if (!result.success) throw new ApiError('http', 'Redemption code was not accepted.', 409)
	return result
}

/**
 * POST /api/user/topup/orders —— 创建一个待支付的充值订单。本地订单保持
 * 待支付状态，直到出现真实支付确认才会给钱包入账。
 */
export async function openTopup(body: OpenTopupRequest): Promise<TopupOrder> {
	if (!body.user_key.trim()) throw new ApiError('http', 'Top-up user_key is required.', 422)
	const currency = body.currency.trim().toUpperCase()
	if (!/^[A-Z][A-Z0-9_]{0,15}$/.test(currency)) {
		throw new ApiError('http', 'Top-up currency must be a nonempty currency or points code.', 422)
	}
	if (!Number.isFinite(body.amount) || body.amount <= 0) {
		throw new ApiError('http', 'Top-up amount must be positive and finite.', 422)
	}
	return onMissingRoute(
		api.post<TopupOrder>('/api/user/topup/orders', body),
		() =>
			updateLocalRewardsLedger((ledger) => {
				const key = `order-${crypto.randomUUID()}`
				ledger.wallet.user_key = body.user_key
				ledger.orders.unshift({
					key,
					currency,
					amount: body.amount,
					state: 'pending',
					provider: body.provider ?? 'manual',
					created_at: new Date().toISOString(),
				})
				return { order_id: key }
			}).result,
	)
}

/** GET /api/user/topup/orders —— 响应体是裸的 `{"items":[...]}`。 */
export async function fetchTopupOrders(): Promise<TopupOrderView[]> {
	return onMissingRoute(
		api.get<{ items: TopupOrderView[] }>('/api/user/topup/orders').then((res) => res.items ?? []),
		() => readLocalRewardsLedger().orders,
	)
}

/** GET /api/affiliate/invitees —— 响应体是裸的 `{"items":[...]}`。 */
export async function fetchInvitees(): Promise<InviteeView[]> {
	return onMissingRoute(
		api.get<{ items: InviteeView[] }>('/api/affiliate/invitees').then((res) => res.items ?? []),
		() => readLocalRewardsLedger().invitees,
	)
}
