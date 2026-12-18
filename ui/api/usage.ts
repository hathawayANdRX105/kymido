// 用量端点 —— 同时适配精简的 Zig DTO 与 Ferrite 更完整的行。

import { api, ApiError } from './client.js'
import { itemsFromWire, type Wire } from './kymido_compat.js'

/** Ferrite 返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** GET /api/log/trend —— 按模型的小时或天用量分桶。 */
export interface UsageTrendRowDto {
	bucket: string
	model_name: string
	tokens: number
	quota: number
	calls: number
	latency_ms: number
	first_token_ms: number
	ft_calls: number
	/** 桶内输入、输出与缓存读取之和；旧后端缺字段时为 0。 */
	prompt_tokens: number
	completion_tokens: number
	cached_tokens: number
	cache_creation_tokens: number
}

/** GET /api/log/top?by=user|model —— 一行用量排行。 */
export interface UsageTopRowDto {
	name: string
	tokens: number
	quota: number
	calls: number
	previous_tokens: number
}

/** GET /api/log/self —— 一行用量日志，投影为控制台所需结构。 */
export interface UsageLogDto {
	id: string
	log_type: number
	user_key: string
	username: string
	token_name: string
	channel_name: string
	model_name: string
	prompt_tokens: number
	completion_tokens: number
	total_tokens: number
	cached_tokens: number
	cache_creation_tokens: number
	reasoning_tokens: number
	quota: number
	use_time_ms: number
	first_token_ms: number
	is_stream: boolean
	ip: string
	request_id: string
	status_code: number
	finish_reason: string | null
	client_type: string
	reasoning_effort: string
	created_at: string
}

/** GET /api/log/self/stat —— 当前用户的聚合值，投影为控制台指标。 */
export interface UsageStatDto {
	quota: number
	requests: number
	rpm: number
	tpm: number
}

// Zig 以美元存储费用；控制台的额度格式化器按每美元 500,000
// 内部单位换算。
const QUOTA_PER_USD = 500_000

function text(value: unknown, fallback = ''): string {
	return typeof value === 'string' ? value : fallback
}

function finite(value: unknown, fallback = 0): number {
	return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function costToQuota(value: unknown): number {
	const quota = Math.round(finite(value) * QUOTA_PER_USD)
	if (!Number.isSafeInteger(quota))
		throw new ApiError('decode', 'Usage cost is outside the supported quota range.')
	return quota
}

function selfLogFromWire(raw: Wire): UsageLogDto {
	// 详情选择依赖账本行的稳定 id；缺失或空 id 是解码错误，
	// 绝不用页码位置伪造键。
	if (typeof raw.id !== 'string' || raw.id === '')
		throw new ApiError('decode', 'Usage log row is missing a stable id.')
	const model = text(raw.model_name) || text(raw.model)
	const channel = text(raw.channel_name) || text(raw.channel) || text(raw.channel_key)
	const prompt = finite(raw.prompt_tokens ?? raw.prompt)
	const completion = finite(raw.completion_tokens ?? raw.completion)
	return {
		id: raw.id,
		log_type: finite(raw.log_type),
		user_key: text(raw.user_key),
		username: text(raw.username, '—'),
		token_name: text(raw.token_name) || text(raw.token_key, '—'),
		// Zig 的 UsageView 没有渠道关联。破折号表示明确未知，
		// 既不是臆造的渠道，也不是空值。
		channel_name: channel || '—',
		model_name: model || '—',
		prompt_tokens: prompt,
		completion_tokens: completion,
		total_tokens: finite(raw.total_tokens ?? prompt + completion),
		cached_tokens: finite(raw.cached_tokens),
		cache_creation_tokens: finite(raw.cache_creation_tokens),
		reasoning_tokens: finite(raw.reasoning_tokens),
		quota: raw.quota === undefined ? costToQuota(raw.cost) : finite(raw.quota),
		use_time_ms: finite(raw.use_time_ms ?? raw.duration_ms),
		first_token_ms: finite(raw.first_token_ms),
		is_stream: raw.is_stream === true || raw.is_stream === 1,
		ip: text(raw.ip),
		request_id: text(raw.request_id),
		status_code: finite(raw.status_code),
		finish_reason: raw.finish_reason == null ? null : text(raw.finish_reason),
		// Zig 没有客户端/思考强度列；破折号明确表达这一点。
		client_type: text(raw.client_type, '—'),
		reasoning_effort: text(raw.reasoning_effort, '—'),
		created_at: text(raw.created_at),
	}
}

export function usageTopRowFromWire(raw: Wire): UsageTopRowDto {
	return {
		name: text(raw.name),
		tokens: finite(raw.tokens ?? raw.total_tokens),
		quota: raw.quota === undefined ? costToQuota(raw.total_cost ?? raw.cost) : finite(raw.quota),
		calls: finite(raw.calls),
		previous_tokens: finite(raw.previous_tokens),
	}
}

function trendRowFromWire(raw: Wire): UsageTrendRowDto {
	return {
		bucket: text(raw.bucket) || text(raw.day),
		// 模型为空表示平台级聚合桶，与总览图表中有文档说明的
		// 未归因序列一致。
		model_name: text(raw.model_name) || text(raw.model),
		tokens: finite(raw.tokens ?? raw.total_tokens),
		quota: raw.quota === undefined ? costToQuota(raw.total_cost ?? raw.cost) : finite(raw.quota),
		calls: finite(raw.calls),
		latency_ms: finite(raw.latency_ms),
		first_token_ms: finite(raw.first_token_ms),
		ft_calls: finite(raw.ft_calls),
		prompt_tokens: finite(raw.prompt_tokens),
		completion_tokens: finite(raw.completion_tokens),
		cached_tokens: finite(raw.cached_tokens),
		cache_creation_tokens: finite(raw.cache_creation_tokens),
	}
}

function pageTotal(raw: unknown): number | undefined {
	if (Array.isArray(raw)) return undefined
	const total = (raw as Wire | null)?.total
	return typeof total === 'number' && Number.isFinite(total) ? total : undefined
}

/**
 * GET /api/log/top?by=user —— 给定时间窗内有消耗的去重用户。
 * Zig 目前返回裸数组；Ferrite 返回 `{items}`。
 */
export async function listTopUsers(
	limit = 50,
	start?: string,
	end?: string,
): Promise<UsageTopRowDto[]> {
	const window = [
		start ? `&start=${encodeURIComponent(start)}` : '',
		end ? `&end=${encodeURIComponent(end)}` : '',
	].join('')
	const raw = await api.get<unknown>(`/api/log/top?by=user&limit=${limit}${window}`)
	return itemsFromWire(raw).map(usageTopRowFromWire)
}

/**
 * GET /api/log/trend —— 按模型的完整窗口分桶，支持小时与天。
 * 时间边界统一发送 UTC 秒精度，与服务端时间戳校验保持一致。
 */
export async function listUsageTrend(
	days?: number,
	granularity: 'hour' | 'day' = 'hour',
): Promise<UsageTrendRowDto[]> {
	const suffix =
		days === undefined
			? ''
			: `&start=${encodeURIComponent(new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString().replace(/\.\d{3}Z$/, 'Z'))}`
	const raw = await api.get<unknown>(`/api/log/trend?granularity=${granularity}${suffix}`)
	return itemsFromWire(raw).map(trendRowFromWire)
}

/** GET /api/log/self/stat —— Zig 返回 total_cost/requests/tokens，而非 rpm/tpm。 */
export async function getSelfStat(): Promise<UsageStatDto> {
	const raw = await api.get<Wire>('/api/log/self/stat')
	if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
		throw new ApiError('decode', 'Usage stat response is malformed.')
	}
	const zig = raw.total_requests !== undefined || raw.total_cost !== undefined
	return {
		quota: zig ? costToQuota(raw.total_cost) : finite(raw.quota),
		requests: zig ? finite(raw.total_requests) : finite(raw.requests),
		// Zig 没有速率窗口字段。保持 UI 为数值，不臆造速率。
		rpm: zig ? 0 : finite(raw.rpm),
		tpm: zig ? 0 : finite(raw.tpm),
	}
}

/**
 * GET /api/log/self —— 当前用户自己的用量日志分页（服务端
 * 分页）。`model` 为精确匹配筛选；`page` 从 1 起。
 */
export async function listSelfLogs(
	model?: string,
	start?: string,
	end?: string,
	page = 1,
	size = 20,
): Promise<{ items: UsageLogDto[]; total?: number }> {
	const modelPart = model ? `&model_name=${encodeURIComponent(model)}` : ''
	const startPart = start ? `&start=${encodeURIComponent(start)}` : ''
	const endPart = end ? `&end=${encodeURIComponent(end)}` : ''
	const raw = await api.get<unknown>(
		`/api/log/self?page=${page}&size=${size}${modelPart}${startPart}${endPart}`,
	)
	const items = itemsFromWire(raw)
	return { items: items.map(selfLogFromWire), total: pageTotal(raw) }
}

/** GET /api/log/channel-stats —— 按渠道分组的累计用量聚合。 */
export interface ChannelStatDto {
	channel_key: string
	tokens: number
	prompt_tokens: number
	cached_tokens: number
	quota: number
	calls: number
	/** `use_time_ms` 之和（非均值）；除以 `calls` 得到平均延迟。 */
	latency_ms: number
	first_token_ms: number
	first_token_calls: number
}

/** GET /api/log/channel-stats —— 仅管理员可用；接受裸列表与信封列表。 */
export async function listChannelStats(): Promise<ChannelStatDto[]> {
	const raw = await api.get<unknown>('/api/log/channel-stats')
	return itemsFromWire(raw).map((row) => ({
		channel_key: text(row.channel_key),
		tokens: finite(row.tokens),
		prompt_tokens: finite(row.prompt_tokens),
		cached_tokens: finite(row.cached_tokens),
		quota: finite(row.quota),
		calls: finite(row.calls),
		latency_ms: finite(row.latency_ms),
		first_token_ms: finite(row.first_token_ms),
		first_token_calls: finite(row.first_token_calls),
	}))
}
