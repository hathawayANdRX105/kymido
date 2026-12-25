// 保留真实的生产者；只控制其公开的 Sheet 与字段绑定缝。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ComponentInternals, Snippet } from 'svelte'
import { render } from 'svelte/server'
import type { ChannelCreateRequest, ChannelUpdateRequest, FetchChannelModelsRequest } from '$api'
import { t } from '$i18n/index.svelte.js'
import ChannelDialog from './channel_dialog.svelte'
import { buildChannelRows, type ChannelRow } from './view_model.js'
import SnippetHarness from '../../../tests/snippet-harness_test.svelte'
import catalogWire from '../../../tests/fixtures/catalog-wire.json'
type ServerSnippet = Snippet & ((internals: ComponentInternals) => void)
type ChildProps = { children?: ServerSnippet }
type FormDialogProps = {
	open: boolean
	busy?: boolean
	onsubmit: () => void | Promise<void>
	oncancel: () => void
	children?: ServerSnippet
}
type InputProps = { id?: string; value: string; ref?: HTMLInputElement | null }
type ComboboxProps = {
	id?: string
	options: { label: string; value: string }[]
	value: string
	placeholder?: string
	searchPlaceholder?: string
	emptyLabel?: string
}
type ButtonProps = {
	variant?: string
	size?: string
	class?: string
	disabled?: boolean
	'aria-label'?: string
	'aria-expanded'?: boolean
	'aria-pressed'?: boolean
	onclick?: () => void | Promise<void>
	children?: ServerSnippet
}

const seam = vi.hoisted(() => ({
	forms: [] as FormDialogProps[],
	inputs: new Map<string, InputProps>(),
	buttons: [] as ButtonProps[],
	iconButtons: [] as ButtonProps[],
	comboboxes: [] as ComboboxProps[],
	fetchModelsMock: vi.fn<(body: FetchChannelModelsRequest) => Promise<string[]>>(),
	passThrough(renderer: { push: () => void; pop: () => void }, props: ChildProps) {
		if (props.children) props.children(renderer as unknown as ComponentInternals)
	},
}))

vi.mock('$api', async (importOriginal) => {
	const actual = (await importOriginal()) as Record<string, unknown>
	return {
		...actual,
		fetchChannelModels: (body: FetchChannelModelsRequest) => seam.fetchModelsMock(body),
	}
})
vi.mock('$kit/form-dialog/index.js', () => ({
	FormDialog: (_internals: ComponentInternals, props: FormDialogProps) => {
		seam.forms.push(props)
		return {}
	},
}))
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
vi.mock('$kit/textarea/index.js', () => ({
	Textarea: (_internals: ComponentInternals, props: InputProps) => {
		if (props.id) seam.inputs.set(props.id, props)
		return {}
	},
}))
vi.mock('$kit/form-panel/index.js', () => ({
	FormPanel: seam.passThrough,
}))
vi.mock('$kit/field/field_label.svelte', () => ({ default: seam.passThrough }))
vi.mock('$kit/form/index.js', async (importOriginal) => ({
	...(await importOriginal<Record<string, unknown>>()),
	ComboboxEditor: (_internals: ComponentInternals, props: ComboboxProps) => {
		seam.comboboxes.push(props)
		return {}
	},
}))
vi.mock('$kit/select/index.js', () => ({
	Root: seam.passThrough,
	Trigger: seam.passThrough,
	Content: seam.passThrough,
	Item: seam.passThrough,
}))
vi.mock('$kit/icon-button/index.js', () => ({
	IconButton: (renderer: { push: () => void; pop: () => void }, props: ButtonProps) => {
		seam.iconButtons.push(props)
		seam.passThrough(renderer, props)
		return {}
	},
}))
vi.mock('$ui/icon/index.js', () => ({
	Icon: () => ({}),
	LlmIcon: () => ({}),
}))
vi.mock('$kit/button/index.js', () => ({
	Button: (renderer: { push: () => void; pop: () => void }, props: ButtonProps) => {
		seam.buttons.push(props)
		seam.passThrough(renderer, props)
		return {}
	},
	// 三态动作按钮沿用 kit Button 的变体表，mock 里需要给出同名的空实现。
	buttonVariants: () => '',
}))
vi.mock('$kit/badge/index.js', () => ({
	Badge: seam.passThrough,
}))

const sampleRow = buildChannelRows([catalogWire.nullableChannel], {})[0]!

// 模型参数默认值（上下文 1m / 输出 64k / 思考 max / 输入含图片）。
const defaultModelConfig = {
	context_window: 1000000,
	output_max: 64000,
	efforts: ['max'],
	capabilities: ['text', 'vision'],
}

beforeEach(() => {
	seam.forms.length = 0
	seam.inputs.clear()
	seam.buttons.length = 0
	seam.iconButtons.length = 0
	seam.comboboxes.length = 0
	seam.fetchModelsMock.mockReset()
})

function renderFields(form: FormDialogProps): string {
	seam.inputs.clear()
	seam.buttons.length = 0
	seam.iconButtons.length = 0
	seam.comboboxes.length = 0
	return render(SnippetHarness, { props: { children: form.children } }).body
}
function createDialog(row: ChannelRow | null = sampleRow) {
	const onsubmit = vi
		.fn<(key: string | null, body: ChannelCreateRequest | ChannelUpdateRequest) => Promise<void>>()
		.mockResolvedValue(undefined)
	const props = { headerPresets: [], onsubmit }
	let show!: (row?: ChannelRow | null) => void
	Object.defineProperty(props, 'show', {
		set(value: typeof show) {
			show = value
		},
	})
	void render(ChannelDialog, { props }).body
	expect(show).toBeTypeOf('function')
	show(row)
	const form = seam.forms.at(-1)!
	expect(form.open).toBe(true)
	renderFields(form)
	return {
		root: form,
		onsubmit,
		show,
		submit: async () => {
			await form.onsubmit()
		},
		cancel: () => {
			form.oncancel()
		},
		busy: () => Boolean(form.busy),
	}
}

function deferred() {
	let resolve!: () => void
	let reject!: (cause: Error) => void
	const promise = new Promise<void>((accept, refuse) => {
		resolve = accept
		reject = refuse
	})
	return { promise, resolve, reject }
}

describe('渠道抽屉的纯配置提交', () => {
	it('无关编辑下保留上游映射、请求头与已存密钥，不提交权重/分组/状态', async () => {
		const row = buildChannelRows(
			[
				{
					...catalogWire.nullableChannel,
					models: [{ alias: 'gpt-test', upstream: 'provider-model' }],
					settings: { headers: { 'User-Agent': 'kymido/1.0' } },
				},
			],
			{},
		)[0]!
		const dialog = createDialog(row)
		expect(seam.inputs.get('channel-keys')!.value).toBe('')
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledExactlyOnceWith(row.key, {
			name: 'Example',
			channel_type: 'openai',
			base_url: 'https://upstream.example.test',
			models: [{ alias: 'gpt-test', upstream: 'provider-model', ...defaultModelConfig }],
			test_model: '',
			remark: '',
			settings: { headers: { 'User-Agent': 'kymido/1.0' } },
		})
		expect(dialog.root.open).toBe(false)
	})

	it('从行快照提交纯配置编辑体', async () => {
		const row = buildChannelRows(
			[
				{
					...catalogWire.nullableChannel,
					name: '12abc',
					models: [{ alias: '001.5-model', upstream: '001.5-model' }],
				},
			],
			{},
		)[0]!
		const dialog = createDialog(row)
		dialog.show(row)
		renderFields(dialog.root)
		expect(seam.inputs.get('channel-name')!.value).toBe('12abc')
		expect(seam.inputs.get('channel-base-url')!.value).toBe('https://upstream.example.test')
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledOnce()
		expect(dialog.onsubmit.mock.calls[0]![0]).toBe(row.key)
		expect(JSON.parse(JSON.stringify(dialog.onsubmit.mock.calls[0]![1]))).toEqual({
			name: '12abc',
			channel_type: 'openai',
			base_url: 'https://upstream.example.test',
			models: [{ alias: '001.5-model', upstream: '001.5-model', ...defaultModelConfig }],
			test_model: '',
			remark: '',
			settings: {},
		})
	})
	// Purpose：历史分组目录移除后，无分组渠道仍可编辑保存，不被空分组拦截锁死。
	// Scenario：后端返回 groups: [] 的渠道，即使编辑器中没有任何分组选中，只修改备注并提交。
	// Acceptance：更新提交放行并只含渠道配置字段，不携带 groups/weight/status。
	it('允许编辑无分组渠道而不阻塞保存', async () => {
		const row = buildChannelRows([{ ...catalogWire.nullableChannel, groups: [] }], {})[0]!
		const dialog = createDialog(row)
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledExactlyOnceWith(row.key, {
			name: 'Example',
			channel_type: 'openai',
			base_url: 'https://upstream.example.test',
			models: [],
			test_model: '',
			remark: '',
			settings: {},
		})
		const submitted = dialog.onsubmit.mock.calls[0]![1]
		expect(submitted).not.toHaveProperty('groups')
		expect(submitted).not.toHaveProperty('weight')
		expect(submitted).not.toHaveProperty('status')
		expect(dialog.root.open).toBe(false)
	})

	it('无上游获取记录时禁用了清理按钮', () => {
		const dialog = createDialog()
		renderFields(dialog.root)
		const cleanupBtn = seam.buttons.find(
			(btn) => btn['aria-label'] === t('relay.channels.form.models_cleanup'),
		)!
		expect(cleanupBtn.disabled).toBe(true)
	})

	it('呈现当前失败并允许重试', async () => {
		const dialog = createDialog()
		dialog.onsubmit.mockRejectedValueOnce(new Error('Current channel write failed'))
		await dialog.submit()
		expect(dialog.root.open).toBe(true)
		expect(renderFields(dialog.root)).toContain('Current channel write failed')
		expect(dialog.busy()).toBe(false)
		expect(seam.inputs.get('channel-name')!.value).toBe('Example')
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledTimes(2)
		expect(dialog.root.open).toBe(false)
	})
})

describe('渠道抽屉的代次隔离', () => {
	it.each([
		['resolve', 'cancel'],
		['reject', 'cancel'],
		['resolve', 'dismiss'],
		['reject', 'dismiss'],
		['resolve', 'show'],
		['reject', 'show'],
	])('迟到的 A %s 在 %s 后被栅栏且 B 重新打开', async (settlement, close) => {
		const dialog = createDialog()
		const first = deferred()
		const second = deferred()
		dialog.onsubmit.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
		const pendingA = dialog.submit()
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledTimes(1)
		if (close === 'cancel') dialog.cancel()
		if (close === 'dismiss') dialog.root.open = false
		if (close !== 'show') {
			expect(dialog.root.open).toBe(false)
			renderFields(dialog.root)
			expect(dialog.busy()).toBe(false)
		}
		dialog.show({ ...sampleRow, key: 'channel-b', name: 'Channel B', remark: 'B edit' })
		renderFields(dialog.root)
		const pendingB = dialog.submit()
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledTimes(2)
		expect(dialog.onsubmit.mock.calls.map(([key]) => key)).toEqual([sampleRow.key, 'channel-b'])
		if (settlement === 'resolve') first.resolve()
		else first.reject(new Error('Old channel write failed'))
		await pendingA
		expect(dialog.root.open).toBe(true)
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledTimes(2)
		expect(renderFields(dialog.root)).not.toContain('Old channel write failed')
		expect(seam.inputs.get('channel-name')!.value).toBe('Channel B')
		second.resolve()
		await pendingB
		expect(dialog.root.open).toBe(false)
		renderFields(dialog.root)
		expect(dialog.busy()).toBe(false)
	})
})

describe('渠道抽屉的密钥按钮', () => {
	// Purpose：密钥是按钮形态，删除一个后提交剩余完整列表（不再多行文本框）。
	// Scenario：渠道带两个密钥，点第一个 chip 的删除按钮再保存。
	// Acceptance：chip 数从 2 变 1；提交体带 keys=['sk-beta-secret']。
	it('删除一个密钥后提交剩余完整列表', async () => {
		const row = buildChannelRows(
			[{ ...catalogWire.nullableChannel, keys: ['sk-alpha-secret', 'sk-beta-secret'] }],
			{},
		)[0]!
		const dialog = createDialog(row)
		const label = t('relay.channels.form.key_remove')
		expect(seam.iconButtons.filter((btn) => btn['aria-label'] === label)).toHaveLength(2)
		seam.iconButtons.find((btn) => btn['aria-label'] === label)!.onclick?.()
		renderFields(dialog.root)
		expect(seam.iconButtons.filter((btn) => btn['aria-label'] === label)).toHaveLength(1)
		await dialog.submit()
		expect(dialog.onsubmit).toHaveBeenCalledExactlyOnceWith(row.key, {
			name: 'Example',
			channel_type: 'openai',
			base_url: 'https://upstream.example.test',
			models: [],
			test_model: '',
			remark: '',
			settings: {},
			keys: ['sk-beta-secret'],
		})
	})

	// Purpose：没动过密钥就不回传 keys（后端留空 = 保留已存密钥）。
	// Scenario：带一个密钥打开编辑，改别的字段后保存。
	// Acceptance：提交体不含 keys 字段。
	it('密钥未变时提交体不带 keys', async () => {
		const row = buildChannelRows([{ ...catalogWire.nullableChannel, keys: ['sk-only-secret'] }], {})[0]!
		const dialog = createDialog(row)
		await dialog.submit()
		const body = dialog.onsubmit.mock.calls[0]![1]
		expect(body).not.toHaveProperty('keys')
	})
})
