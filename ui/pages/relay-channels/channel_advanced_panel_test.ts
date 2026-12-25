// 测活分区：测活提示词是预设按钮组（ChoiceButton），随 probe / probeDraft 请求一起发出；
// 探活历史已移除，测活回复由 ProbeResultPanel 展示。
// 只控制 Combobox / ChoiceButton / Button 三个缝，直接驱动回调。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ComponentInternals, Snippet } from 'svelte'
import { render } from 'svelte/server'
import type { MonitorProbeDraftRequest, MonitorProbeResultDto, ProbePromptPresetDto } from '$api'
import { t } from '$i18n/index.svelte.js'
import ChannelAdvancedPanel from './channel_advanced_panel.svelte'

type ChildProps = { children?: Snippet & ((internals: ComponentInternals) => void) }
type ComboboxProps = {
	id?: string
	options: { label: string; value: string }[]
	value: string
	placeholder?: string
}
type ChoiceProps = { label: string; selected?: boolean; onclick?: () => void }
type ButtonProps = { 'aria-label'?: string; onclick?: () => void | Promise<void>; children?: Snippet }

const seam = vi.hoisted(() => ({
	comboboxes: [] as ComboboxProps[],
	choices: [] as ChoiceProps[],
	buttons: [] as ButtonProps[],
	passThrough(renderer: { push: () => void; pop: () => void }, props: ChildProps) {
		if (props.children) props.children(renderer as unknown as ComponentInternals)
	},
}))

vi.mock('$kit/form-panel/index.js', () => ({ FormPanel: seam.passThrough }))
vi.mock('$kit/field/index.js', () => ({
	Group: seam.passThrough,
	Field: seam.passThrough,
	Description: seam.passThrough,
	Label: seam.passThrough,
}))
vi.mock('$kit/button/index.js', () => ({
	Button: (renderer: { push: () => void; pop: () => void }, props: ButtonProps) => {
		seam.buttons.push(props)
		seam.passThrough(renderer, props)
		return {}
	},
}))
vi.mock('$kit/badge/index.js', () => ({ Badge: seam.passThrough }))
vi.mock('$kit/input/index.js', () => ({ Input: () => ({}) }))
vi.mock('$kit/form/index.js', async (importOriginal) => ({
	...(await importOriginal<Record<string, unknown>>()),
	ChoiceButton: (_internals: ComponentInternals, props: ChoiceProps) => {
		seam.choices.push(props)
		return {}
	},
	ComboboxEditor: (_internals: ComponentInternals, props: ComboboxProps) => {
		seam.comboboxes.push(props)
		return {}
	},
}))

const presets: ProbePromptPresetDto[] = [
	{ key: '1', name: '模型能力概览', prompt: '请用中文说明你当前使用的模型名称。' },
	{ key: '2', name: '代码审查', prompt: '请审查以下需求的实现风险。' },
]

beforeEach(() => {
	seam.comboboxes.length = 0
	seam.choices.length = 0
	seam.buttons.length = 0
})

const okResult: MonitorProbeResultDto = {
	ok: true,
	status: 'ok',
	status_code: 200,
	latency_ms: 12,
	model: 'm1',
	error_msg: '',
	reply: '我是测试模型。',
}

function renderPanel(props: Record<string, unknown>) {
	// .body 是惰性渲染的消费入口：必须读一次才会执行子组件与 mock。
	const body = render(ChannelAdvancedPanel, { props } as never).body
	return {
		body,
		probeButton: () =>
			seam.buttons.find((btn) => btn['aria-label'] === t('relay.channels.form.test_model_btn')),
		choice: (label: string) => seam.choices.find((entry) => entry.label === label),
	}
}

// 测活提示词 textarea（内容含预设/草稿文本，区别于请求头 JSON 的 textarea）。
function promptTextarea(body: string): string {
	const tags = body.match(/<textarea[^>]*>[\s\S]*?<\/textarea>/g) ?? []
	const tag = tags.find((entry) => entry.includes('请审查') || entry.includes('请用中文'))
	if (!tag) throw new Error('prompt textarea not found in rendered body')
	return tag
}

describe('测活提示词预设按钮', () => {
	// Purpose：测活提示词预设默认选中第一条，测试请求带上它的 prompt。
	// Scenario：打开渠道（模型能力概览在第一条），点「立即测试」。
	// Acceptance：onprobe 收到第一条预设的 prompt；第一条按钮是选中态。
	it('默认带第一条预设提示词发起测活', async () => {
		const onprobe = vi
			.fn<(key: string, model?: string, prompt?: string) => Promise<MonitorProbeResultDto>>()
			.mockResolvedValue(okResult)
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: { key: 'ch-1' },
			probePromptPresets: presets,
			onprobe,
		})
		expect(seam.choices.map((entry) => entry.label)).toEqual(['模型能力概览', '代码审查'])
		expect(panel.choice('模型能力概览')?.selected).toBe(true)
		expect(panel.choice('代码审查')?.selected).toBe(false)
		await panel.probeButton()?.onclick?.()
		expect(onprobe).toHaveBeenCalledExactlyOnceWith('ch-1', 'm1', '请用中文说明你当前使用的模型名称。')
	})

	// Purpose：点选另一条预设按钮后，测活改用该预设的 prompt。
	// Scenario：点「代码审查」再点「立即测试」。
	// Acceptance：onprobe 收到第二条预设的 prompt。
	it('切换预设按钮后测活带新提示词', async () => {
		const onprobe = vi
			.fn<(key: string, model?: string, prompt?: string) => Promise<MonitorProbeResultDto>>()
			.mockResolvedValue(okResult)
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: { key: 'ch-1' },
			probePromptPresets: presets,
			onprobe,
		})
		panel.choice('代码审查')?.onclick?.()
		await panel.probeButton()?.onclick?.()
		expect(onprobe).toHaveBeenLastCalledWith('ch-1', 'm1', '请审查以下需求的实现风险。')
	})

	// Purpose：再点已选中的预设解锁为草稿（可编辑），重选预设回到锁定预览。
	// Scenario：依次点「代码审查」（选中锁定）、再点它（解锁草稿）、再点「模型能力概览」（回锁）。
	// Acceptance：三次后立即测试分别带走：代码审查预设文本（锁定预览）→
	// 草稿初始值（同预设文本，此后可编辑）→ 概览预设文本（回锁）。
	// 解锁后 textarea 不再 disabled 由浏览器截图与 data-draft 属性双保险验证。
	it('再点已选预设解锁为草稿，重选回锁', async () => {
		const onprobe = vi
			.fn<(key: string, model?: string, prompt?: string) => Promise<MonitorProbeResultDto>>()
			.mockResolvedValue(okResult)
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: { key: 'ch-1' },
			probePromptPresets: presets,
			onprobe,
		})
		// 初始锁定第一条；点「代码审查」选中并锁定它。
		expect(promptTextarea(panel.body)).toContain('disabled')
		panel.choice('代码审查')?.onclick?.()
		await panel.probeButton()?.onclick?.()
		expect(onprobe).toHaveBeenLastCalledWith('ch-1', 'm1', '请审查以下需求的实现风险。')
		// 再点同一条：解锁为草稿（初始文本同预设，可编辑）。
		panel.choice('代码审查')?.onclick?.()
		await panel.probeButton()?.onclick?.()
		expect(onprobe).toHaveBeenLastCalledWith('ch-1', 'm1', '请审查以下需求的实现风险。')
		// 重选另一条：回到锁定预览。
		panel.choice('模型能力概览')?.onclick?.()
		await panel.probeButton()?.onclick?.()
		expect(onprobe).toHaveBeenLastCalledWith('ch-1', 'm1', '请用中文说明你当前使用的模型名称。')
	})

	// Purpose：未保存渠道的草稿测活同样带提示词。
	// Scenario：新建渠道（editing=null）直接点测试。
	// Acceptance：onprobedraft 收到 prompt 字段。
	it('草稿测活带提示词', async () => {
		const onprobedraft = vi
			.fn<(body: MonitorProbeDraftRequest) => Promise<MonitorProbeResultDto>>()
			.mockResolvedValue(okResult)
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: null,
			probePromptPresets: presets,
			baseUrl: 'https://x.example',
			keys: 'sk-1',
			onprobedraft,
		})
		await panel.probeButton()?.onclick?.()
		expect(onprobedraft.mock.calls[0]![0]).toMatchObject({
			base_url: 'https://x.example',
			model: 'm1',
			prompt: '请用中文说明你当前使用的模型名称。',
		})
	})

	// Purpose：还没有预设时给出指引而不是空按钮组。
	// Scenario：预设列表为空。
	// Acceptance：正文含「先去预设新建」提示，没有提示词按钮。
	it('无预设时提示去预设新建', () => {
		const panel = renderPanel({
			testModel: '',
			modelOptions: [],
			editing: { key: 'ch-1' },
			probePromptPresets: [],
		})
		expect(panel.body).toContain(t('relay.channels.form.probe_prompt_no_presets'))
		expect(seam.choices).toHaveLength(0)
	})

	// Purpose：测活区拆成三个独立面板（预设内容 / 请求头 / 响应情况），无描述。
	// Scenario：编辑已有渠道，渠道 settings 带 headers。
	// Acceptance：请求头面板显示 JSON；响应面板显示空态；旧描述文案不再出现。
	it('三个面板：预设内容、请求头（JSON）、响应情况，无描述', () => {
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: { key: 'ch-1' },
			probePromptPresets: presets,
			settings: { headers: { 'X-Request-Id': 'abc' } },
		})
		expect(panel.body).toContain('X-Request-Id')
		expect(panel.body).toContain('"abc"')
		expect(panel.body).toContain(t('relay.channels.form.probe_response_empty'))
		expect(panel.body).not.toContain(t('relay.channels.form.test_model_desc'))
		expect(panel.body).not.toContain(t('relay.channels.form.probe_prompt_desc'))
		expect(panel.body).not.toContain(t('relay.channels.form.remark_desc'))
	})

	// Purpose：渠道无自定义请求头时，请求头面板显示后端默认出站头（kymido UA），只读。
	// Scenario：编辑渠道，settings 不带 headers。
	// Acceptance：正文含默认 UA 的 JSON，且该 textarea 为 disabled。
	it('无自定义请求头时显示默认出站头', () => {
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: { key: 'ch-1' },
			probePromptPresets: presets,
		})
		const headersTextarea =
			panel.body?.match(/<textarea[^>]*>[\s\S]*?kymido\/0\.1[\s\S]*?<\/textarea>/)?.at(0) ?? ''
		expect(headersTextarea).toContain('kymido/0.1')
		expect(headersTextarea).toContain('disabled')
	})

	// Purpose：还没测过时响应面板显示空态文案。
	// Scenario：初始状态。
	// Acceptance：正文含响应空态提示。
	it('未测活时响应面板显示空态', () => {
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: { key: 'ch-1' },
			probePromptPresets: presets,
		})
		expect(panel.body).toContain(t('relay.channels.form.probe_response_empty'))
	})

	// Purpose：测活历史从测活区移除；测活模型下拉仍在。
	// Scenario：编辑已有渠道。
	// Acceptance：正文不再出现探活历史标题；模型下拉存在。
	it('探活历史已移除，模型下拉仍在', () => {
		const panel = renderPanel({
			testModel: 'm1',
			modelOptions: [{ label: 'm1', value: 'm1' }],
			editing: { key: 'ch-1' },
			probePromptPresets: presets,
		})
		expect(panel.body).not.toContain('探活历史')
		expect(seam.comboboxes.find((box) => box.id === 'channel-test-model')).toBeTruthy()
	})
})
