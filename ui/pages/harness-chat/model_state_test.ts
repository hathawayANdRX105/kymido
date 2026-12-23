import { describe, expect, it } from 'vitest'
import type { HarnessChannelView, HarnessModelView } from '$api'
import { HarnessModelState } from './model_state.svelte.js'

const model: HarnessModelView = {
	model: 'model-a',
	alias: 'Model A',
	context_window: 128000,
	output_max: 0,
	efforts: ['low'],
	supports_text: true,
	supports_vision: false,
	configured: true,
}

function channel(key: string, models: HarnessModelView[]): HarnessChannelView {
	return {
		key,
		name: key,
		icon: '',
		channel_type: 'openai',
		base_url: 'https://example.test/v1',
		models,
		key_count: 0,
		headers: null,
	}
}

describe('Harness 模型当前选择', () => {
	it('已保存选择失效时不静默替换成首个渠道模型', () => {
		const state = new HarnessModelState()
		state.channels = [channel('channel-a', [model])]
		state.selected = { channel_key: 'deleted-channel', model: 'deleted-model', thinking: 'high' }

		expect(state.current).toBeNull()
	})

	it('没有显式选择时回落到首个可用模型', () => {
		const state = new HarnessModelState()
		const firstAvailable = channel('channel-b', [model])
		state.channels = [channel('channel-a', []), firstAvailable]
		state.selected = { channel_key: '', model: '', thinking: 'off' }

		expect(state.current).toEqual({ channel: firstAvailable, model })
	})

	it('默认思考程度是 max', () => {
		const state = new HarnessModelState()
		expect(state.selected.thinking).toBe('max')
	})
})
