import { describe, expect, it } from 'vitest'
import type { ChannelDto, HarnessChannelView } from '$api'
import { buildModelCards } from './model_cards.js'

const group: HarnessChannelView = {
	key: 'group-owner',
	name: 'owner',
	icon: '',
	channel_type: 'openai',
	base_url: 'https://api-1.example.com/v1',
	key_count: 1,
	headers: null,
	models: [
		{
			model: 'Model 1',
			alias: 'Model 1',
			context_window: 0,
			output_max: 0,
			efforts: [],
			supports_text: true,
			supports_vision: false,
			configured: true,
			base_url: 'https://api-2.example.com/v1',
			source_key: 'alias-key-1234',
		},
	],
}

const channel: ChannelDto = {
	key: 'channel-key-5678',
	name: '渠道 1',
	channel_type: 'openai',
	base_url: 'https://upstream-1.example.com/v1',
	key_count: 1,
	keys: null,
	models: ['gpt-4o', { alias: 'claude', upstream: 'claude-upstream' }],
	groups: [],
	weight: 1,
	status: 1,
	tags: null,
	settings: null,
	test_model: null,
	remark: '',
	created_at: '',
	updated_at: '',
}

describe('模型菜单卡片数据', () => {
	it('汇总 combo 与渠道内部模型，副标题是渠道省略名加 id', () => {
		const cards = buildModelCards([group], [channel])
		expect(cards.map((card) => card.name)).toEqual(['Model 1', 'gpt-4o', 'claude'])
		expect(cards[0].subtitle).toBe('api-2.exam…')
		expect(cards[0].sourceId).toBe('alias-key-1234')
		expect(cards[1].subtitle).toBe('upstream-1…')
		expect(cards[1].sourceId).toBe('channel-key-5678')
		expect(cards[1].kind).toBe('channel')
	})

	it('combo tab 只取 combo 卡片', () => {
		const combos = buildModelCards([group], []).filter((card) => card.kind === 'combo')
		expect(combos).toHaveLength(1)
		expect(combos[0].source?.model.model).toBe('Model 1')
	})
})
