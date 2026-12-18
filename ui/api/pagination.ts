// 列表分页适配层：后端列表端点统一返回 { items, total, page, size } 信封。
// 全量消费者按页顺序收齐数据，避免旧实现只取第一页（最多 100 条）而静默截断；
// 主列表页面则直接读取单页信封，保留服务端分页语义。

import { api, ApiError } from './client.js'
import { t } from '$i18n/index.svelte.js'

/** 后端分页信封；`total` 缺省表示改造前的旧版全量响应。 */
export interface PaginatedItemsDto<T> {
	items: T[]
	total?: number
	page?: number
	size?: number
}

/** 分页端点返回的完整信封；四个字段都由服务端归一化后给出。 */
export interface PageDto<T> {
	items: T[]
	total: number
	page: number
	size: number
}

/** 与后端一致的单页上限。 */
export const PAGE_SIZE_MAX = 100

/** 页数安全上限；到顶仍未收齐说明服务端分页契约被破坏。 */
export const PAGE_CAP = 1000

/** 主列表分页的默认页大小。 */
export const PAGE_SIZE_DEFAULT = 20

export interface ListAllPagesOptions {
	/** 调用方显式指定页大小；仍会被压进 1..=100。 */
	size?: number
	signal?: AbortSignal
}

/** 读取一页并替换 page/size；过滤条件与参数顺序保持路径原样。 */
async function fetchPage<T>(
	path: string,
	page: number,
	size: number,
	signal?: AbortSignal,
): Promise<PaginatedItemsDto<T>> {
	const queryAt = path.indexOf('?')
	const base = queryAt < 0 ? path : path.slice(0, queryAt)
	const params = new URLSearchParams(queryAt < 0 ? '' : path.slice(queryAt + 1))
	params.delete('page')
	params.delete('size')
	params.set('page', String(page))
	params.set('size', String(size))
	const body = await api.get<PaginatedItemsDto<T>>(`${base}?${params.toString()}`, signal)
	if (!body || typeof body !== 'object' || !Array.isArray(body.items))
		throw new ApiError('decode', t('relay.api.decode_failed'))
	return body
}

/**
 * 抓取单个分页。`page` 从 1 起，`size` 压进 1..=100；
 * 响应缺少服务端归一化的 total/page/size 时按 decode 错误处理。
 */
export async function listPage<T>(
	path: string,
	page = 1,
	size = PAGE_SIZE_DEFAULT,
	signal?: AbortSignal,
): Promise<PageDto<T>> {
	const pageNo = Number.isFinite(page) && page > 0 ? Math.trunc(page) : 1
	const pageSize = Number.isFinite(size)
		? Math.min(Math.max(Math.trunc(size), 1), PAGE_SIZE_MAX)
		: PAGE_SIZE_MAX
	const body = await fetchPage<T>(path, pageNo, pageSize, signal)
	if (
		typeof body.total !== 'number' ||
		!Number.isFinite(body.total) ||
		typeof body.page !== 'number' ||
		typeof body.size !== 'number'
	)
		throw new ApiError('decode', t('relay.api.decode_failed'))
	return { items: body.items, total: body.total, page: body.page, size: body.size }
}

/**
 * 顺序抓取所有分页，直到累计条数达到 `total`。
 *
 * - 保留路径上除 page/size 外的全部过滤条件，且 page/size 只出现一次；
 * - page 从 1 开始，size 不超过 100；
 * - 空页立即结束（服务端已无更多数据）；
 * - 缺省 `total` 视为旧版单页响应；
 * - 任何一页的信封缺少合法 `items` 数组都按 decode 错误处理；
 * - 到达页数安全上限仍未收齐时抛 decode 错误，绝不返回残缺数组。
 */
export async function listAllPages<T>(
	path: string,
	options: ListAllPagesOptions = {},
): Promise<T[]> {
	const queryAt = path.indexOf('?')
	const pathParams = new URLSearchParams(queryAt < 0 ? '' : path.slice(queryAt + 1))
	const pathSize = pathParams.get('size')
	const requestedSize = options.size ?? (pathSize === null ? PAGE_SIZE_MAX : Number(pathSize))
	const size = Number.isFinite(requestedSize)
		? Math.min(Math.max(Math.trunc(requestedSize), 1), PAGE_SIZE_MAX)
		: PAGE_SIZE_MAX
	const items: T[] = []
	for (let page = 1; ; page += 1) {
		if (page > PAGE_CAP) throw new ApiError('decode', t('relay.api.decode_failed'))
		const body = await fetchPage<T>(path, page, size, options.signal)
		items.push(...body.items)
		if (body.items.length === 0) return items
		if (typeof body.total !== 'number' || !Number.isFinite(body.total)) return items
		if (items.length >= body.total) return items
	}
}