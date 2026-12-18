// 权益端点 —— 当前用户的权益、管理员按用户/商品查询、发放与撤销。
//
// 权益是商品的一次发放实例：budgets 是发放时从商品限额复制的预算快照。
// 写操作直接走 api：端点不存在时显式失败，不做本地兜底。

import { api } from './client.js'
import { listPage, PAGE_SIZE_DEFAULT, type PageDto } from './pagination.js'

/** 权益预算：某个 target 在 period 周期内的上限与已用量。 */
export interface GrantBudgetView {
	target: string
	unit: string
	period: string
	limit_value: number
	used_value: number
	period_start: string
	window_seconds?: number | null
	reset_at: string | null
}

/** 权益视图：一次商品发放的只读投影。 */
export interface GrantView {
	key: string
	user_key: string
	product_key: string
	category: string
	product_name: string
	source: string
	granted_at: string
	expires_at: string | null
	revoked_at: string | null
	budgets: GrantBudgetView[]
}

/** POST /api/grants —— 管理员给指定用户发放商品权益。 */
export interface GrantIssueRequest {
	user_key: string
	product_key: string
}

/** GET /api/user/grants 与 GET /api/grants 的分页信封。 */
export type GrantPage = PageDto<GrantView>

/** GET /api/user/grants?page=&size= —— 当前用户的权益。 */
export function listMyGrants(page = 1, size = PAGE_SIZE_DEFAULT): Promise<GrantPage> {
	return listPage<GrantView>('/api/user/grants', page, size)
}

/**
 * GET /api/grants?user_key=&product_key=&page=&size= —— 管理员查询权益。
 * 过滤条件为空时省略对应参数；分页参数始终由 listPage 显式传递。
 */
export function listGrants(
	userKey: string | null = null,
	productKey: string | null = null,
	page = 1,
	size = PAGE_SIZE_DEFAULT,
): Promise<GrantPage> {
	const params = new URLSearchParams()
	const user = userKey?.trim()
	const product = productKey?.trim()
	if (user) params.set('user_key', user)
	if (product) params.set('product_key', product)
	const query = params.toString()
	return listPage<GrantView>(query ? `/api/grants?${query}` : '/api/grants', page, size)
}

/** POST /api/grants —— 发放权益。 */
export function issueGrant(body: GrantIssueRequest): Promise<GrantView> {
	return api.post<GrantView>('/api/grants', body)
}

/** DELETE /api/grants/{key} —— 撤销权益（软删）。 */
export function revokeGrant(key: string): Promise<unknown> {
	return api.delete(`/api/grants/${encodeURIComponent(key)}`)
}

/** POST /api/grants/{key}/simulate —— 管理员模拟一次命中该权益的请求，结算落账。 */
export function simulateGrantUsage(key: string): Promise<unknown> {
	return api.post(`/api/grants/${encodeURIComponent(key)}/simulate`)
}
