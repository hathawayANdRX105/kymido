// 兑换码端点 —— 列表、批量生成与禁用。本地兜底使用
// 与奖励相同的会话账本，避免已兑换的码与钱包出现偏差。

import { api, ApiError } from './client.js'
import { onMissingRoute } from './local_data.js'
import {
	readLocalRewardsLedger,
	updateLocalRewardsLedger,
	type StoredRedemption,
} from './local_rewards_state.js'

/** 后端返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** 兑换码视图。状态：1 = 未使用，2 = 已兑换，3 = 已禁用。 */
export interface RedemptionView {
	key: string
	code_preview: string
	quota: number
	status: number
	/** 商品码关联的商品；非空时兑换发放权益而不是配额。 */
	product_key?: string | null
	redeemed_by: string | null
	redeemed_at: string | null
	created_at: string
}

export interface RedemptionList {
	items: RedemptionView[]
	total: number
}

function localSeed(): StoredRedemption[] {
	const now = Date.now()
	return Array.from({ length: 9 }, (_, index) => ({
		key: `local-redemption-${index + 1}`,
		code_preview: `fx-${index.toString(16)}${'9364'.slice(0, 4)}****${(10000 + index * 137).toString(16)}`,
		quota: [100000, 500000, 1000000][index % 3],
		status: index % 4 === 0 ? 3 : index % 3 === 0 ? 2 : 1,
		redeemed_by: index % 3 === 0 && index % 4 !== 0 ? 'local-user' : null,
		redeemed_at:
			index % 3 === 0 && index % 4 !== 0 ? new Date(now - index * 60000).toISOString() : null,
		created_at: new Date(now - index * 3600000).toISOString(),
	}))
}

function view(row: StoredRedemption): RedemptionView {
	const { code: _plaintext, ...publicRow } = row
	return publicRow
}

function localPage(
	status: number | null,
	page: number | null,
	size: number | null,
): RedemptionList {
	let rows = readLocalRewardsLedger().redemptions
	if (rows.length === 0) {
		// 首次播种一次，随后与真实写入共用同一份原子账本。
		updateLocalRewardsLedger((ledger) => {
			ledger.redemptions = localSeed()
		})
		rows = readLocalRewardsLedger().redemptions
	}
	let filtered = status == null ? rows : rows.filter((row) => row.status === status)
	const total = filtered.length
	if (page != null || size != null) {
		const pageNo = Number.isFinite(page) && (page ?? 1) > 0 ? Math.trunc(page ?? 1) : 1
		const pageSize = Number.isFinite(size)
			? Math.min(Math.max(Math.trunc(size ?? 100), 1), 100)
			: 100
		filtered = filtered.slice((pageNo - 1) * pageSize, pageNo * pageSize)
	}
	return { items: filtered.map(view), total }
}

export async function listRedemptions(
	status: number | null,
	page: number | null,
	size: number | null,
): Promise<RedemptionList> {
	const params = new URLSearchParams()
	if (status != null) params.set('status', String(status))
	if (page != null) params.set('page', String(page))
	if (size != null) params.set('size', String(size))
	const qs = params.toString()
	const path = qs ? `/api/redemption?${qs}` : '/api/redemption'
	return onMissingRoute(
		api
			.get<ItemsDto<RedemptionView>>(path)
			.then((dto) => ({ items: dto.items ?? [], total: dto.total ?? 0 })),
		() => localPage(status, page, size),
	)
}

export async function generateRedemptions(
	quota: number,
	count: number,
	productKey: string | null = null,
): Promise<string[]> {
	// 商品码才带 product_key；额度码保持旧请求体，避免契约抖动。
	const body = productKey ? { quota, count, product_key: productKey } : { quota, count }
	return onMissingRoute(
		api.post<{ codes: string[] }>('/api/redemption', body).then((resp) => resp.codes),
		() => {
			if (!Number.isSafeInteger(quota) || quota <= 0) {
				throw new ApiError('http', 'Redemption quota must be a positive safe integer.', 422)
			}
			if (!Number.isSafeInteger(count) || count < 1 || count > 100) {
				throw new ApiError('http', 'Redemption count must be an integer from 1 to 100.', 422)
			}
			return updateLocalRewardsLedger((ledger) => {
				if (ledger.redemptions.length === 0) ledger.redemptions = localSeed()
				const now = new Date().toISOString()
				const codes: string[] = []
				for (let index = 0; index < count; index += 1) {
					const code = `fx-${crypto.randomUUID().replaceAll('-', '')}`
					codes.push(code)
					ledger.redemptions.unshift({
						key: `local-redemption-${crypto.randomUUID()}`,
						code,
						code_preview: code.slice(0, 7) + '****' + code.slice(-4),
						quota,
						status: 1,
						redeemed_by: null,
						redeemed_at: null,
						created_at: now,
					})
				}
				return codes
			}).result
		},
	)
}

export function disableRedemption(key: string): Promise<unknown> {
	return onMissingRoute(
		api.delete(`/api/redemption/${key}`),
		() =>
			updateLocalRewardsLedger((ledger) => {
				const row = ledger.redemptions.find((item) => item.key === key)
				if (!row) throw new ApiError('http', 'Redemption code not found.', 404)
				if (row.status === 2) throw new ApiError('http', 'A redeemed code cannot be disabled.', 409)
				row.status = 3
				return { ok: true }
			}).result,
	)
}
