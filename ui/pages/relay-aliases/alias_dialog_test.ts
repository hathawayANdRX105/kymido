// 通过其公开的 show、FormDialog 与绑定 props 驱动真实的仅 diff 编辑器。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ComponentInternals, Snippet } from 'svelte'
import { render } from 'svelte/server'
import type { AliasUpdateRequest } from '$api'
import type { IconSelection } from '$ui/icon/index.js'
import AliasDialog from './alias_dialog.svelte'
import SnippetHarness from '../../../tests/snippet-harness_test.svelte'
import { buildAliasRows, type AliasRow } from './view_model.js'
import catalogWire from '../../../tests/fixtures/catalog-wire.json'

type ServerSnippet = Snippet & ((internals: ComponentInternals) => void)
type ChildProps = { children?: ServerSnippet }
type FormProps = {
	open: boolean
	busy: boolean
	onsubmit: () => Promise<void>
	oncancel: () => void
	children: ServerSnippet
}
type InputProps = { id: string; value: string; ref?: HTMLInputElement | null }
type PickerProps = { value: IconSelection | null }
type SwitchProps = { id: string; checked: boolean; disabled?: boolean }

const seam = vi.hoisted(() => ({
	forms: [] as FormProps[],
	inputs: new Map<string, InputProps>(),
	switches: new Map<string, SwitchProps>(),
	pickers: [] as PickerProps[],
	passThrough: (internals: ComponentInternals, props: ChildProps) => {
		props.children?.(internals)
		return {}
	},
}))

vi.mock('$kit/form-dialog/index.js', () => ({
	FormDialog: (_internals: ComponentInternals, props: FormProps) => {
		seam.forms.push(props)
		return {}
	},
}))
vi.mock('$kit/field/index.js', () => ({
	Group: seam.passThrough,
	Field: seam.passThrough,
	Label: seam.passThrough,
	Description: seam.passThrough,
}))
vi.mock('$kit/input/index.js', () => ({
	Input: (_internals: ComponentInternals, props: InputProps) => {
		seam.inputs.set(props.id, props)
		return {}
	},
}))
vi.mock('$kit/textarea/index.js', () => ({
	Textarea: (_internals: ComponentInternals, props: InputProps) => {
		seam.inputs.set(props.id, props)
		return {}
	},
}))
vi.mock('$ui/pages/presets/preset_picker.svelte', () => ({
	default: seam.passThrough,
}))
vi.mock('$kit/form-panel/index.js', () => ({
	FormPanel: seam.passThrough,
}))
vi.mock('$kit/icon-picker/index.js', () => ({
	IconPicker: (_internals: ComponentInternals, props: PickerProps) => {
		seam.pickers.push(props)
		return {}
	},
}))
vi.mock('$kit/field/field_label.svelte', () => ({ default: seam.passThrough }))
vi.mock('$kit/form/index.js', async (importOriginal) => ({
	...(await importOriginal<Record<string, unknown>>()),
	SwitchEditor: (_internals: ComponentInternals, props: SwitchProps) => {
		seam.switches.set(props.id, props)
		return {}
	},
}))

const sampleRow = buildAliasRows([catalogWire.alias], [])[0]!

beforeEach(() => {
	seam.forms.length = 0
	seam.inputs.clear()
	seam.switches.clear()
	seam.pickers.length = 0
})

function renderFields(form: FormProps): string {
	seam.inputs.clear()
	seam.switches.clear()
	seam.pickers.length = 0
	return render(SnippetHarness, { props: { children: form.children } }).body
}

function createDialog(row: AliasRow = sampleRow) {
	const onsubmit = vi
		.fn<(key: string, body: AliasUpdateRequest) => Promise<void>>()
		.mockResolvedValue(undefined)
	const props = { onsubmit }
	let show!: (row: AliasRow) => void
	Object.defineProperty(props, 'show', {
		set(value: typeof show) {
			show = value
		},
	})

	void render(AliasDialog, { props }).body
	expect(show).toBeTypeOf('function')
	show(row)
	const form = seam.forms.at(-1)!
	expect(form.open).toBe(true)
	renderFields(form)
	return { form, onsubmit, show }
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

describe('别名对话框的提交语义', () => {
	// Purpose：未改动的别名必须保持省略，不能变成人为的编辑。
	// Scenario：公开 show 打开规范别名，FormDialog 在未改动字段的情况下提交。
	// Acceptance：对话框关闭且不调用更新回调。
	it('不为未声明上下文的未改动别名发起写入', async () => {
		const { form, onsubmit } = createDialog()
		await form.onsubmit()
		expect(onsubmit).not.toHaveBeenCalled()
		expect(form.open).toBe(false)
	})

	it('保存手动 LLM 图标', async () => {
		const { form, onsubmit } = createDialog()
		seam.pickers.at(-1)!.value = { category: 'llm', name: 'gpt' }
		await form.onsubmit()
		expect(onsubmit).toHaveBeenCalledExactlyOnceWith(sampleRow.key, { llm_icon: 'gpt' })
	})

	// Purpose：数值解析不得改变独立的字符串名称或状态 diff 语义。
	// Scenario：只编辑文本别名名称与状态开关。
	// Acceptance：精确的 diff 请求体仅包含受支持的变更。
	it('保留名称与状态更新语义', async () => {
		const { form, onsubmit } = createDialog()
		seam.inputs.get('alias-name')!.value = '001.5-model'
		seam.switches.get('alias-status')!.checked = false
		await form.onsubmit()
		expect(onsubmit).toHaveBeenCalledExactlyOnceWith(sampleRow.key, {
			name: '001.5-model',
			status: 0,
		})
		expect(form.open).toBe(false)
	})

	// Purpose：栅栏过期请求不得压制当前目标的错误。
	// Scenario：一次实际改动的别名提交被拒绝后重试。
	// Acceptance：表单保留编辑内容，渲染错误，并在重试成功后关闭。
	it('让当前失败保持可见且可重试', async () => {
		const { form, onsubmit } = createDialog()
		seam.inputs.get('alias-name')!.value = 'edited-alias'
		onsubmit.mockRejectedValueOnce(new Error('Current alias write failed'))
		await form.onsubmit()
		expect(form.open).toBe(true)
		expect(form.busy).toBe(false)
		expect(renderFields(form)).toContain('Current alias write failed')
		expect(seam.inputs.get('alias-name')!.value).toBe('edited-alias')
		await form.onsubmit()
		expect(onsubmit).toHaveBeenCalledTimes(2)
		expect(form.open).toBe(false)
	})
})

describe('别名对话框的代次隔离', () => {
	// Purpose：A 迟到的 resolve/reject/finally 不得关闭、覆盖或解除重新打开的 B 的 busy。
	// Scenario：一个挂起的 A 被取消/关闭，或被 show(B) 替换；B 开始自己的挂起编辑。
	// Acceptance：两个变更各自保留原来的 key，但只有 B 能影响其当前对话框状态。
	it.each([
		['resolve', 'cancel'],
		['reject', 'cancel'],
		['resolve', 'dismiss'],
		['reject', 'dismiss'],
		['resolve', 'show'],
		['reject', 'show'],
	])('迟到的 A %s 在 %s 后被栅栏且 B 重新打开', async (settlement, close) => {
		const { form, onsubmit, show } = createDialog()
		const first = deferred()
		const second = deferred()
		onsubmit.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
		seam.inputs.get('alias-name')!.value = 'Alias A edit'
		const pendingA = form.onsubmit()
		// SSR 快照朴素的 busy props；重复提交才会观察到真实的锁。
		await form.onsubmit()
		expect(onsubmit).toHaveBeenCalledTimes(1)
		if (close === 'cancel') form.oncancel()
		if (close === 'dismiss') form.open = false
		if (close !== 'show') {
			expect(form.open).toBe(false)
			expect(form.busy).toBe(false)
		}
		show({ ...sampleRow, key: 'alias-b', name: 'Alias B' })
		renderFields(form)
		seam.inputs.get('alias-name')!.value = 'Alias B edit'
		const pendingB = form.onsubmit()
		await form.onsubmit()
		expect(onsubmit).toHaveBeenCalledTimes(2)
		expect(onsubmit.mock.calls.map(([key]) => key)).toEqual([sampleRow.key, 'alias-b'])
		if (settlement === 'resolve') first.resolve()
		else first.reject(new Error('Old alias write failed'))
		await pendingA
		expect(form.open).toBe(true)
		await form.onsubmit()
		expect(onsubmit).toHaveBeenCalledTimes(2)
		expect(renderFields(form)).not.toContain('Old alias write failed')
		expect(seam.inputs.get('alias-name')!.value).toBe('Alias B edit')
		second.resolve()
		await pendingB
		expect(form.open).toBe(false)
		expect(form.busy).toBe(false)
	})
})
