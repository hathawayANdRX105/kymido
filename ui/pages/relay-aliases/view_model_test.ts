import { describe, expect, it } from 'vitest'
import type { ChannelDto, ModelAliasDto } from '$api'
import { buildAliasRows } from './view_model.js'
import catalogWire from '../../../tests/fixtures/catalog-wire.json'

describe('别名页投影', () => {
	// Purpose：未配置模型的渠道不得臆造别名关系。
	// Scenario：真实别名与共享的可空渠道样例并存。
	// Acceptance：别名保持可见，且没有关联渠道。
	it('渠道模型为 null 时仍让别名可用', () => {
		const channel: ChannelDto = catalogWire.nullableChannel
		const alias: ModelAliasDto = catalogWire.alias
		const row = buildAliasRows([alias], [channel])[0]
		expect(row.key).toBe(alias.key)
		expect(row.channels).toEqual([])
	})

	it('把已保存的 LLM 图标投影到别名卡片', () => {
		const row = buildAliasRows([{ ...catalogWire.alias, llm_icon: 'deepseek' }], [])[0]
		expect(row.owner).toBe('owner')
		expect(row.llmIcon).toBe('deepseek')
	})

	it('uses alias routing as the authoritative channel summary', () => {
		const channel: ChannelDto = {
			...catalogWire.nullableChannel,
			models: [{ alias: 'gpt-test', upstream: 'old-upstream' }],
		}
		const alias: ModelAliasDto = {
			...catalogWire.alias,
			routing: {
				strategy: 'priority',
				tiers: [
					{
						id: 'primary',
						priority: 5,
						context_window: 0,
						selector: 'p2c',
						routes: [{ channel_key: channel.key, upstream_model: 'routed-upstream', weight: 2 }],
					},
				],
			},
		}
		const row = buildAliasRows([alias], [channel])[0]
		expect(row.channels).toEqual([{ name: channel.name, upstreams: ['routed-upstream'] }])
	})
})
