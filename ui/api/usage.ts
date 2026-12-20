// 用量端点 —— 适配本地服务的行形状。
//
// `quota` 已经是内部单位（500_000 = $1），这里直接透传，
// 不再从美元费用字段换算。

import { api } from './client.js'
import { itemsFromWire, type Wire } from './kymido_compat.js'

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

function text(value: unknown, fallback = ''): string {
	return typeof value === 'string' ? value : fallback
}

function finite(value: unknown, fallback = 0): number {
	return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

export function usageTopRowFromWire(raw: Wire): UsageTopRowDto {
	return {
		name: text(raw.name),
		tokens: finite(raw.tokens),
		quota: finite(raw.quota),
		calls: finite(raw.calls),
		previous_tokens: finite(raw.previous_tokens),
	}
}

function trendRowFromWire(raw: Wire): UsageTrendRowDto {
	return {
		bucket: text(raw.bucket),
		// 模型为空表示平台级聚合桶，与总览图表中有文档说明的
		// 未归因序列一致。
		model_name: text(raw.model_name),
		tokens: finite(raw.tokens),
		quota: finite(raw.quota),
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

/**
 * GET /api/log/top?by=user —— 给定时间窗内有消耗的去重用户。
 * 服务端返回裸数组；`itemsFromWire` 同时兼容 `{items}` 信封。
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
