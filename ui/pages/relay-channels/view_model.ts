// 渠道页视图模型：渠道行 + 探针/账本派生的卡片指标。
//
// 探针来源 = `GET /api/monitor/{key}`（最近 30 条探针记录）：成功/错误
// 率与首字节延迟。用量来源 = `GET /api/log/channel-stats`：
// 即缓存率、TPS 与用量背后的全时段每渠道令牌合计。

import {
	channelModelAlias,
	type ChannelDto,
	type ChannelModel,
	type ChannelMonitorDto,
	type ModelAliasDto,
	type ChannelStatDto,
} from '$api'
function average(values: number[]): number | null {
	if (values.length === 0) return null
	return values.reduce((sum, value) => sum + value, 0) / values.length
}

export interface ChannelMetrics {
	firstByteMs: number | null
	/** 首字节回退为总延迟时为 true（无流式探针）。 */
	firstByteFallback: boolean
	/** 探针成功率（取探针历史，回退到可用率）。 */
	successRate: number | null
	errorRate: number | null
	/** 缓存 prompt 令牌数 / prompt 令牌数，统计范围为整个消耗账本。 */
	cacheRate: number | null
	/** 每秒令牌数：总令牌数 / 总请求毫秒数。 */
	tps: number | null
	/** 全时段消耗的令牌数；合计请求失败时为 null。 */
	usageTokens: number | null
}

export interface ChannelRow {
	key: string
	name: string
	channelType: string
	baseUrl: string
	keyCount: number
	models: string[]
	testModel: string | null
	remark: string
	metrics: ChannelMetrics
	raw: ChannelDto
}

export function channelAliasesForRoute(
	channelKey: string,
	models: readonly ChannelModel[] | null,
	aliases: readonly ModelAliasDto[],
): ModelAliasDto[] {
	return aliases.filter((alias) =>
		alias.routing
			? alias.routing.tiers.some((tier) =>
					tier.routes.some((route) => route.channel_key === channelKey),
				)
			: (models ?? []).some((model) => channelModelAlias(model) === alias.name),
	)
}

export function buildChannelRows(
	channels: ChannelDto[],
	monitors: Record<string, ChannelMonitorDto>,
	stats: ChannelStatDto[] | null = null,
): ChannelRow[] {
	const statsByKey = new Map((stats ?? []).map((row) => [row.channel_key, row]))
	return channels.map((channel) => {
		const monitor = monitors[channel.key]
		const history = monitor?.history ?? []
		// 历史按最新在前排序；求均值不依赖顺序。
		const firstTokens = history
			.map((row) => row.first_token_ms)
			.filter((value): value is number => value !== null && value > 0)
		const latencies = history.map((row) => row.latency_ms)
		const firstByteMs = firstTokens.length > 0 ? average(firstTokens) : average(latencies)
		const firstByteFallback = firstTokens.length === 0 && latencies.length > 0

		let successRate: number | null = null
		if (history.length > 0) {
			successRate = history.filter((row) => row.ok).length / history.length
		} else if (
			monitor?.availability.availability !== null &&
			monitor?.availability.availability !== undefined
		) {
			successRate = monitor.availability.availability
		}

		const stat = statsByKey.get(channel.key)
		const cacheRate =
			stat !== undefined && stat.prompt_tokens > 0 ? stat.cached_tokens / stat.prompt_tokens : null
		const tps =
			stat !== undefined && stat.latency_ms > 0 ? (stat.tokens / stat.latency_ms) * 1000 : null

		return {
			key: channel.key,
			name: channel.name,
			channelType: channel.channel_type,
			baseUrl: channel.base_url,
			keyCount: channel.key_count,
			models: [...new Set((channel.models ?? []).map(channelModelAlias).filter(Boolean))],
			testModel: channel.test_model,
			remark: channel.remark,
			metrics: {
				firstByteMs,
				firstByteFallback,
				successRate,
				errorRate: successRate === null ? null : 1 - successRate,
				cacheRate,
				tps,
				// 合计请求成功但该渠道无行，表示零用量。
				usageTokens: stats === null ? null : (stat?.tokens ?? 0),
			},
			raw: channel,
		}
	})
}
