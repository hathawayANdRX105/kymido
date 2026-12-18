import { describe, expect, it } from 'vitest'
import type {
	ChannelDto,
	ChannelModel,
	ChannelMonitorDto,
	ChannelStatDto,
	ModelAliasDto,
	MonitorHistoryDto,
} from '$api'
import { buildChannelRows, channelAliasesForRoute } from './view_model.js'
import catalogWire from '../../../tests/fixtures/catalog-wire.json'

const channel: ChannelDto = catalogWire.nullableChannel
const probe = (ok: boolean, first: number | null, latency: number): MonitorHistoryDto => ({
	id: 1,
	channel_key: channel.key,
	channel_name: channel.name,
	model: 'probe-model',
	ok,
	status_code: ok ? 200 : 502,
	latency_ms: latency,
	error_kind: ok ? '' : 'upstream_error',
	message: '',
	mode: 'chat',
	first_token_ms: first,
	created_at: '2026-11-26T00:00:00Z',
})
const monitor = (history: MonitorHistoryDto[], availability: number | null): ChannelMonitorDto => ({
	history,
	availability: {
		channel_key: channel.key,
		days: 30,
		total: history.length,
		ok_count: history.filter((row) => row.ok).length,
		availability,
		avg_latency_ms: null,
	},
})

describe('渠道页投影', () => {
	// Purpose：合法的 null 模型列表不能让渠道页崩溃。
	// Scenario：共享的 Serde 样例没有配置任何模型或探针。
	// Acceptance：行保留其身份/原始有线数据，并展示空的模型列表。
	it('投影可为 null 的模型列表而不臆造映射', () => {
		const row = buildChannelRows([channel], {})[0]
		expect(row.key).toBe(channel.key)
		expect(row.models).toEqual([])
		expect(row.raw.models).toBeNull()
		expect(row.metrics.firstByteMs).toBeNull()
	})

	// Purpose：精化后的卡片展示探针与账本指标，且时间窗口一致。
	// Scenario：2 个探针（1 个成功）、6k tokens / 3s 请求时间、4k prompt 中 1k 已缓存。
	// Acceptance：成功/失败率来自探针；缓存率/TPS/用量来自汇总。
	it('投影探针比率与累计消耗指标', () => {
		const stats: ChannelStatDto[] = [
			{
				channel_key: channel.key,
				tokens: 6000,
				prompt_tokens: 4000,
				cached_tokens: 1000,
				quota: 0,
				calls: 2,
				latency_ms: 3000,
				first_token_ms: 300,
				first_token_calls: 1,
			},
		]
		const monitors = {
			[channel.key]: monitor([probe(true, 100, 200), probe(false, null, 400)], null),
		}
		const row = buildChannelRows([channel], monitors, stats)[0]
		expect(row.metrics.successRate).toBe(0.5)
		expect(row.metrics.errorRate).toBe(0.5)
		expect(row.metrics.firstByteMs).toBe(100)
		expect(row.metrics.firstByteFallback).toBe(false)
		expect(row.metrics.cacheRate).toBe(0.25)
		expect(row.metrics.tps).toBe(2000)
		expect(row.metrics.usageTokens).toBe(6000)
	})

	// Purpose：不可用的汇总必须渲染为未知，绝不能渲染成零或 NaN。
	// Scenario：channel-stats 请求失败且不存在探针历史。
	// Acceptance：消耗类指标为 null，而可用率仍然参与成功率计算。
	it('账本汇总不可用时把指标降级为 null', () => {
		const monitors = { [channel.key]: monitor([], 0.25) }
		const row = buildChannelRows([channel], monitors, null)[0]
		expect(row.metrics.successRate).toBe(0.25)
		expect(row.metrics.errorRate).toBe(0.75)
		expect(row.metrics.firstByteMs).toBeNull()
		expect(row.metrics.cacheRate).toBeNull()
		expect(row.metrics.tps).toBeNull()
		expect(row.metrics.usageTokens).toBeNull()
	})

	// Purpose：成功的汇总中缺少该渠道意味着真实用量的零。
	// Scenario：账本有响应，但该渠道没有任何消耗行。
	// Acceptance：用量为 0 而非 null；各项比率仍为未知。
	it('把缺失的汇总行视为零用量', () => {
		const row = buildChannelRows([channel], {}, [])[0]
		expect(row.metrics.usageTokens).toBe(0)
		expect(row.metrics.cacheRate).toBeNull()
		expect(row.metrics.firstByteMs).toBeNull()
	})

	it('links legacy string and object channel mappings to their public aliases', () => {
		const aliases = [
			{ key: 'string-alias', name: 'string-model' },
			{ key: 'object-alias', name: 'object-model' },
			{ key: 'unrelated', name: 'other-model' },
		] as ModelAliasDto[]
		const channelModels: ChannelModel[] = [
			'string-model',
			{ alias: 'object-model', upstream: 'provider-model' },
		]

		expect(
			channelAliasesForRoute('channel-1', channelModels, aliases).map((alias) => alias.key),
		).toEqual(['string-alias', 'object-alias'])
		expect(
			channelAliasesForRoute('channel-1', channelModels, []).map((alias) => alias.key),
		).toEqual([])
	})
})
