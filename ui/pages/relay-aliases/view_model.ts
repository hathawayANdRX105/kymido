// 别名页面视图模型：把 `/api/models` 与 `/api/channel`
// 汇合成一行卡片数据（价格、上下文、状态与渠道/上游关系）。
//
// 用量与探针指标不再进卡片；它们归统计页（见 pages/relay-stats）。

import {
	channelModelAlias,
	channelModelUpstream,
	type ChannelDto,
	type ModelAliasDto,
	type AliasRouting,
} from '$api'
// 仅元数据消费：直接从目录模块取解析函数，不经过 barrel，避免打包品牌 SVG。
import { parseLlmIconName, type LlmIconName } from '$ui/icon/catalog.js'

export interface AliasChannel {
	name: string
	upstreams: string[]
}

export interface AliasRow {
	key: string
	name: string
	description: string
	owner: string
	llmIcon: LlmIconName | null
	enabled: boolean
	inputPer1k: number
	outputPer1k: number
	multiplier: number
	contextWindow: number | null
	channels: AliasChannel[]
	routing?: AliasRouting | null
}

export function buildAliasRows(aliases: ModelAliasDto[], channels: ChannelDto[]): AliasRow[] {
	const channelsByAlias = new Map<string, AliasChannel[]>()
	for (const channel of channels) {
		const seen = new Set<string>()
		for (const entry of channel.models ?? []) {
			const alias = channelModelAlias(entry)
			if (!alias || seen.has(alias)) continue
			seen.add(alias)
			const list = channelsByAlias.get(alias) ?? []
			const upstream = channelModelUpstream(entry)
			const existing = list.find((item) => item.name === channel.name)
			if (existing) {
				if (upstream && !existing.upstreams.includes(upstream)) existing.upstreams.push(upstream)
			} else {
				list.push({ name: channel.name, upstreams: upstream ? [upstream] : [] })
			}
			channelsByAlias.set(alias, list)
		}
	}

	return aliases
		.map((alias) => {
			const relatedChannels = alias.routing
				? channels.flatMap((channel) => {
						const upstreams = alias.routing!.tiers.flatMap((tier) =>
							tier.routes
								.filter((route) => route.channel_key === channel.key)
								.map((route) => route.upstream_model),
						)
						return upstreams.length ? [{ name: channel.name, upstreams }] : []
					})
				: (channelsByAlias.get(alias.name) ?? [])

			return {
				key: alias.key,
				name: alias.name,
				description: alias.description ?? '',
				owner: alias.owner,
				llmIcon: parseLlmIconName(alias.llm_icon),
				enabled: alias.status === 1,
				inputPer1k: alias.input_per_1k,
				outputPer1k: alias.output_per_1k,
				multiplier: alias.multiplier,
				contextWindow: alias.context_window,
				channels: relatedChannels,
				routing: alias.routing,
			}
		})
		.sort((a, b) => a.name.localeCompare(b.name))
}
