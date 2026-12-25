// 渠道基本信息分区：连接（解析）面板置顶，名称由 URL 自动推导。
// 只控制 ConnectionFields / Input / ProtocolSelect 三个缝，直接驱动回调。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ComponentInternals, Snippet } from 'svelte'
import { render } from 'svelte/server'
import ChannelBasicPanel from './channel_basic_panel.svelte'
import SnippetHarness from '../../../tests/snippet-harness_test.svelte'
import type { ParsedUpstream } from '$helper/upstream_paste_parse.js'

type ChildProps = { children?: Snippet & ((internals: ComponentInternals) => void) }
type InputProps = { id?: string; value: string; oninput?: (event: Event) => void }
type ConnectionProps = {
	baseUrl?: string
	keys?: string
	editing?: boolean
	onparsed?: (parsed: ParsedUpstream) => void
	onurlchange?: (url: string) => void
	details?: Snippet
}

const seam = vi.hoisted(() => ({
	inputs: new Map<string, InputProps>(),
	connection: null as ConnectionProps | null,
	passThrough(renderer: { push: () => void; pop: () => void }, props: ChildProps) {
		if (props.children) props.children(renderer as unknown as ComponentInternals)
	},
}))

vi.mock('$kit/connection-fields/index.js', () => ({
	ConnectionFields: (renderer: { push: () => void; pop: () => void }, props: ConnectionProps) => {
		seam.connection = props
		seam.passThrough(renderer, props as unknown as ChildProps)
		return {}
	},
}))
vi.mock('$kit/form-panel/index.js', () => ({ FormPanel: seam.passThrough }))
vi.mock('$kit/field/index.js', () => ({
	Group: seam.passThrough,
	Field: seam.passThrough,
	Description: seam.passThrough,
	Label: seam.passThrough,
}))
vi.mock('$kit/input/index.js', () => ({
	Input: (_internals: ComponentInternals, props: InputProps) => {
		if (props.id) seam.inputs.set(props.id, props)
		return {}
	},
}))
vi.mock('$kit/protocol-select/index.js', () => ({ ProtocolSelect: () => ({}) }))

beforeEach(() => {
	seam.inputs.clear()
	seam.connection = null
})

function renderPanel(props: Record<string, unknown>) {
	return { body: render(ChannelBasicPanel, { props }).body, inputs: seam.inputs }
}

/** 回调触发后重新渲染 details 片段，读取当前 name。 */
function currentName(): string {
	const details = seam.connection?.details
	if (!details) return ''
	seam.inputs.clear()
	render(SnippetHarness, { props: { children: details } }).body
	return seam.inputs.get('channel-name')?.value ?? ''
}

describe('渠道基本信息分区', () => {
	// Purpose：粘贴解析出 URL 后，渠道名自动填好，不再手输。
	// Scenario：新建渠道，用户粘贴了带 URL 的配置文本。
	// Acceptance：onparsed 给出 URL 后 name（bindable 回写）变成紧凑主机名。
	it('解析出 URL 后自动推导渠道名', () => {
		renderPanel({ name: '', channelType: 'openai', baseUrl: '', keys: '', editing: false })
		expect(seam.connection).not.toBeNull()
		seam.connection!.onparsed?.({ url: 'https://upstream-1.example.com/v1', keys: ['sk-a'] })
		expect(currentName()).toBe('upstream-1.example')
		seam.connection!.onparsed?.({ url: 'https://api.openai.com/v1', keys: ['sk-a'] })
		expect(currentName()).toBe('api.openai')
	})

	// Purpose：推导出的名字与已有渠道重名时自增编号。
	// Scenario：已有 upstream-1.example 与 upstream-1.example 2 两个渠道，再解析同一 URL。
	// Acceptance：name 落到 upstream-1.example 3。
	it('重名时自增编号', () => {
		renderPanel({
			name: '',
			channelType: 'openai',
			baseUrl: '',
			keys: '',
			editing: false,
			existingNames: ['upstream-1.example', 'upstream-1.example 2'],
		})
		seam.connection!.onparsed?.({ url: 'https://upstream-1.example.com/v1', keys: [] })
		expect(currentName()).toBe('upstream-1.example 3')
	})

	// Purpose：用户手动改过名称后，后续解析不再覆盖（尊重人工输入）。
	// Scenario：用户在名称框输入过（oninput）后，又粘贴了另一段配置。
	// Acceptance：名称保持用户输入，不被推导覆盖。
	it('手改过名称后解析不再覆盖', () => {
		renderPanel({ name: '', channelType: 'openai', baseUrl: '', keys: '', editing: false })
		expect(currentName()).toBe('')
		// 模拟用户键入：oninput 置 touched 锁（SSR 下 bind 不回写，锁是被验证的行为）。
		seam.inputs.get('channel-name')!.oninput?.(new Event('input'))
		seam.connection!.onparsed?.({ url: 'https://api.anthropic.com', keys: [] })
		expect(currentName()).toBe('')
	})

	// Purpose：编辑态名称是既定事实，URL 变化不能覆盖已存的名。
	// Scenario：编辑已有渠道，用户改动了 Base URL。
	// Acceptance：编辑态 onurlchange 不改写 name；新建态才推导。
	it('编辑态不被 URL 推导覆盖，新建态可推导', () => {
		renderPanel({ name: 'My Channel', channelType: 'openai', baseUrl: 'https://a.example.com', keys: '', editing: true })
		expect(seam.connection!.editing).toBe(true)
		seam.connection!.onurlchange?.('https://api.anthropic.com')
		expect(currentName()).toBe('My Channel')

		renderPanel({ name: '', channelType: 'openai', baseUrl: '', keys: '', editing: false })
		seam.connection!.onurlchange?.('https://gateway.upstream-1.example.com/v1')
		expect(currentName()).toBe('gateway.upstream-1.example')
	})

	// Purpose：解析回调与 URL 变更回调都接到了连接面板上。
	// Scenario：渲染后检查 ConnectionFields 收到的 props。
	// Acceptance：两个回调都是函数，editing 透传。
	it('连接面板拿到解析与 URL 变更回调', () => {
		renderPanel({ name: 'n', channelType: 'openai', baseUrl: 'u', keys: 'k' })
		expect(seam.connection).toMatchObject({ baseUrl: 'u', keys: 'k', editing: false })
		expect(typeof seam.connection!.onparsed).toBe('function')
		expect(typeof seam.connection!.onurlchange).toBe('function')
	})
})
