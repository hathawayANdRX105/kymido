import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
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

describe('会话级模型选择', () => {
	const modelB: HarnessModelView = { ...model, model: 'model-b', alias: 'Model B' }
	const twoChannels = () => [channel('channel-a', [model]), channel('channel-b', [modelB])]

	// 测试环境没有 window.localStorage：用内存存储替身（真实代码只在 try/catch 里用它）。
	let memory = new Map<string, string>()
	const storage = {
		getItem: (key: string) => memory.get(key) ?? null,
		setItem: (key: string, value: string) => void memory.set(key, value),
		removeItem: (key: string) => void memory.delete(key),
		clear: () => memory.clear(),
	}

	beforeEach(() => {
		memory = new Map()
		vi.stubGlobal('localStorage', storage)
		vi.stubGlobal('window', { localStorage: storage })
	})

	afterEach(() => {
		vi.unstubAllGlobals()
	})

	it('首次绑定会话时快照当时的默认，之后菜单改动只属于这个会话视图', () => {
		const state = new HarnessModelState()
		state.channels = twoChannels()
		state.selected = { channel_key: 'channel-a', model: 'model-a', thinking: 'max' }

		state.bindSession('s1')
		expect(state.active.model).toBe('model-a')

		// 在 s1 里改选 model-b：s1 自己变了；全局种子跟着走（它代表“最近一次选择”，
		// 决定以后新建会话的启动选择），但不会反过来污染已绑定的其它会话。
		state.select('channel-b', 'model-b', 'high')
		expect(state.active).toMatchObject({ channel_key: 'channel-b', model: 'model-b', thinking: 'high' })
		expect(state.selected.model).toBe('model-b')
	})

	it('已绑定的另一个会话不会被这次改动冲掉：切回各自保持自己的模型', () => {
		const state = new HarnessModelState()
		state.channels = twoChannels()
		state.selected = { channel_key: 'channel-a', model: 'model-a', thinking: 'max' }

		state.bindSession('s1')
		state.select('channel-b', 'model-b', 'low')

		// s2 从未绑定：打开时快照当时的种子（最近一次选择）。
		state.bindSession('s2')
		expect(state.active.model).toBe('model-b')
		state.select('channel-a', 'model-a', 'off')

		// 切回 s1：它自己的选择（绑定时快照的）原封不动。
		state.bindSession('s1')
		expect(state.active).toMatchObject({ channel_key: 'channel-b', model: 'model-b', thinking: 'low' })
	})

	it('重复绑定同一会话不重新快照，选择不被冲掉', () => {
		const state = new HarnessModelState()
		state.channels = twoChannels()
		state.selected = { channel_key: 'channel-a', model: 'model-a', thinking: 'max' }

		state.bindSession('s1')
		state.select('channel-b', 'model-b', 'medium')
		state.bindSession('s1')
		expect(state.active.model).toBe('model-b')
	})

	it('分叉继承源会话自己的选择', () => {
		const state = new HarnessModelState()
		state.channels = twoChannels()
		state.selected = { channel_key: 'channel-a', model: 'model-a', thinking: 'max' }

		state.bindSession('s1')
		state.select('channel-b', 'model-b', 'high')
		state.forkSelection('s1', 's9')
		state.unbindSession()
		state.bindSession('s9')
		expect(state.active).toMatchObject({ channel_key: 'channel-b', model: 'model-b', thinking: 'high' })
	})

	it('删除会话同时清掉它的选择，全局默认不受影响', () => {
		const state = new HarnessModelState()
		state.channels = twoChannels()
		state.selected = { channel_key: 'channel-a', model: 'model-a', thinking: 'max' }

		state.bindSession('s1')
		state.select('channel-b', 'model-b', 'low')
		state.dropSelection('s1')
		expect(state.activeSessionId).toBeNull()
		expect(state.sessionSelection).toBeNull()
		expect(localStorage.getItem('kymido.harness.session-selection:s1')).toBeNull()
		expect(state.selected).toMatchObject({ channel_key: 'channel-b', model: 'model-b' })
	})

	it('无 localStorage（隐私模式）时选择只留内存，绑定/切换照常工作', () => {
		const state = new HarnessModelState()
		state.channels = twoChannels()
		state.bindSession('s1')
		state.select('channel-b', 'model-b', 'low')
		state.unbindSession()
		state.bindSession('s2')
		expect(state.active.model).toBe('model-b')
	})
})
