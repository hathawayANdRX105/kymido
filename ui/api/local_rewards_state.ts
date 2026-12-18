// 本地计费演示数据的会话级账本。兑换、钱包与
// 订单变更通过一次 localStorage.setItem 提交，因此失败的写入不会
// 只消耗码却不给钱包入账。

import { ApiError } from './client.js'
import { localValue } from './local_data.js'
import type { AffiliateOverviewView, InviteeView, TopupOrderView, WalletView } from './rewards.js'
import type { RedemptionView } from './redemptions.js'

export interface StoredRedemption extends RedemptionView {
	/** 明文仅为本地生成的码持久化，列表 API 从不返回。 */
	code?: string
}

export interface LocalRewardsLedger {
	wallet: WalletView
	overview: AffiliateOverviewView
	orders: TopupOrderView[]
	invitees: InviteeView[]
	redemptions: StoredRedemption[]
}

const QUOTA_PER_USD = 500_000

const localLedger = localValue<LocalRewardsLedger>('rewards-ledger', () => ({
	wallet: {
		user_key: 'local-user',
		aff_code: 'LOCAL2026',
		balances: [{ currency_code: 'USD', amount: 0, symbol: '$', frozen_amount: 0 }],
		available_i64: 0,
	},
	overview: { user_key: 'local-user', invite_count: 0, total_reward: 0 },
	orders: [],
	invitees: [],
	redemptions: [],
}))

export function readLocalRewardsLedger(): LocalRewardsLedger {
	return localLedger.get()
}

export function updateLocalRewardsLedger<T>(update: (ledger: LocalRewardsLedger) => T): {
	ledger: LocalRewardsLedger
	result: T
} {
	const ledger = localLedger.get()
	const result = update(ledger)
	localLedger.set(ledger)
	return { ledger, result }
}

function usdBalance(wallet: WalletView): NonNullable<WalletView['balances'][number]> {
	const balance = wallet.balances.find((row) => row.currency_code === 'USD') ?? wallet.balances[0]
	if (balance) return balance
	const created = { currency_code: 'USD', amount: 0, symbol: '$', frozen_amount: 0 }
	wallet.balances.push(created)
	return created
}

export function redeemLocalRedemption(key: string): { quota: number; success: true } {
	return updateLocalRewardsLedger((ledger) => {
		const code = ledger.redemptions.find((row) => row.code === key.trim())
		if (!code || code.status !== 1 || !Number.isSafeInteger(code.quota) || code.quota <= 0) {
			throw new ApiError(
				'http',
				'Redemption code is unknown, disabled, already redeemed or invalid.',
				409,
			)
		}
		const available = ledger.wallet.available_i64 + code.quota
		if (!Number.isSafeInteger(available)) {
			throw new ApiError('http', 'Wallet balance would exceed the supported range.', 422)
		}
		const balance = usdBalance(ledger.wallet)
		const amount = balance.amount + code.quota / QUOTA_PER_USD
		if (!Number.isFinite(amount)) {
			throw new ApiError('http', 'Wallet amount would exceed the supported range.', 422)
		}

		code.status = 2
		code.redeemed_by = ledger.wallet.user_key
		code.redeemed_at = new Date().toISOString()
		ledger.wallet.available_i64 = available
		balance.amount = amount
		return { quota: code.quota, success: true as const }
	}).result
}
