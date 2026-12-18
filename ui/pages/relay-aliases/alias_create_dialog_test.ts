// 通过其公开的 show、FormDialog 与绑定属性行使真实的创建生产者。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ComponentInternals, Snippet } from 'svelte'
import { render } from 'svelte/server'
import type { AliasCreateRequest } from '$api'
import { t } from '$i18n/index.svelte.js'
import type { NumericInput } from '$helper/number_input.js'
import type { IconSelection } from '$ui/icon/index.js'
import AliasCreateDialog from './alias_create_dialog.svelte'
import SnippetHarness from '../../../tests/snippet-harness_test.svelte'

type ServerSnippet = Snippet & ((internals: ComponentInternals) => void)
type ChildProps = { children?: ServerSnippet }
type FormProps = {
	open: boolean
	busy: boolean
	onsubmit: () => Promise<void>
	oncancel: () => void
	children: ServerSnippet
}
type InputProps = { id: string; value: NumericInput }
type PickerProps = { value: IconSelection | null }
type RangeProps = { id: string; value: NumericInput }

const seam = vi.hoisted(() => ({
	forms: [] as FormProps[],
	inputs: new Map<string, InputProps>(),
	pickers: [] as PickerProps[],
	ranges: new Map<string, RangeProps>(),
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
vi.mock('$kit/form/index.js', () => ({
	EditorField: seam.passThrough,
	RangeEditor: (_internals: ComponentInternals, props: RangeProps) => {
		seam.ranges.set(props.id, props)
		return {}
	},
}))
vi.mock('$kit/select/index.js', () => ({
	Root: seam.passThrough,
	Trigger: seam.passThrough,
	Content: seam.passThrough,
	Item: seam.passThrough,
}))
vi.mock('$kit/icon-button/index.js', () => ({ IconButton: seam.passThrough }))
vi.mock('$ui/icon/index.js', () => ({ Icon: seam.passThrough }))

beforeEach(() => {
	seam.forms.length = 0
	seam.inputs.clear()
	seam.ranges.clear()
	seam.pickers.length = 0
})

function renderFields(form: FormProps): string {
	seam.inputs.clear()
	seam.ranges.clear()
	seam.pickers.length = 0
	return render(SnippetHarness, { props: { children: form.children } }).body
}

function createDialog() {
	const onsubmit = vi.fn<(body: AliasCreateRequest) => Promise<void>>().mockResolvedValue(undefined)
	const props = { onsubmit }
	let show!: () => void
	Object.defineProperty(props, 'show', {
		set(value: typeof show) {
			show = value
		},
	})
	void render(AliasCreateDialog, { props }).body
	expect(show).toBeTypeOf('function')
	show()
	const form = seam.forms.at(-1)!
	expect(form.open).toBe(true)
	renderFields(form)
	seam.inputs.get('alias-create-name')!.value = 'demo-model'
	seam.inputs.get('alias-create-api-key')!.value = 'sk-test'
	setNumber('alias-create-input-price', 0.125)
	setNumber('alias-create-output-price', 2.5)
	setNumber('alias-create-multiplier', 1.75)
	return { form, onsubmit, show }
}

function setNumber(id: string, value: NumericInput): void {
	const input = seam.inputs.get(id)
	const range = seam.ranges.get(id)
	if (input) input.value = value
	if (range) range.value = value
}

function expectedBody(contextWindow: number | null): AliasCreateRequest {
	return {
		name: 'demo-model',
		owner: 'admin',
		api_key: 'sk-test',
		model_type: 'chat',
		base_url: '',
		capabilities: [],
		rating: {},
		input_per_1k: 0.125,
		output_per_1k: 2.5,
		multiplier: 1.75,
		context_window: contextWindow,
	}
}

describe('别名创建对话框的数值生产者', () => {
	// Purpose：Svelte 5 的数字输入绑定的是数字或 undefined，而不只是字符串。
	// Scenario：保存前四个字段全部变更，使用原生值或空白上下文。
	// Acceptance：一次安全转换产出完整的创建请求体，并在成功后关闭。
	it.each([
		{ input: 0.125, output: 2.5, multiplier: 1.75, context: 4096 },
		{ input: '0.125', output: '2.5', multiplier: '1.75', context: '4096' },
		{ input: 0.125, output: '2.5', multiplier: 1.75, context: undefined },
		{ input: 0.125, output: 2.5, multiplier: '1.75', context: null },
	])(
		'提交编辑后的 $input/$output/$multiplier/$context',
		async ({ input, output, multiplier, context }) => {
			const { form, onsubmit } = createDialog()
			setNumber('alias-create-input-price', input)
			setNumber('alias-create-output-price', output)
			setNumber('alias-create-multiplier', multiplier)
			setNumber('alias-create-context', context)

			await form.onsubmit()

			expect(onsubmit).toHaveBeenCalledExactlyOnceWith(
				expectedBody(context == null || context === '' ? null : Number(context)),
			)
			expect(form.open).toBe(false)
			expect(form.busy).toBe(false)
		},
	)

	// Purpose：空白/缺失的原生上下文必须仍是一次显式的合法清空。
	it.each(['', ' \t '] as const)('把空白上下文 %s 作为 null 提交', async (context) => {
		const { form, onsubmit } = createDialog()
		setNumber('alias-create-context', context)

		await form.onsubmit()

		expect(onsubmit).toHaveBeenCalledExactlyOnceWith(expectedBody(null))
		expect(form.open).toBe(false)
	})

	// Purpose：必填的价格/倍率绑定不得崩溃，也不得静默接受缺失值。
	it.each(
		['alias-create-input-price', 'alias-create-output-price', 'alias-create-multiplier'].flatMap(
			(id) => [null, undefined, '', ' '].map((value) => ({ id, value })),
		),
	)('拒绝缺失的 $id 取值 $value 而不写入', async ({ id, value }) => {
		const { form, onsubmit } = createDialog()
		setNumber(id, value)

		await form.onsubmit()

		expect(onsubmit).not.toHaveBeenCalled()
		expect(form.open).toBe(true)
		expect(form.busy).toBe(false)
		expect(renderFields(form)).toContain(t('relay.aliases.form.price_invalid'))
	})

	// Purpose：上下文转换必须拒绝不完整的、小数的与非有限的原生值。
	it.each([-1, 1.5, '7.5', '12bad', '1e309', Number.NaN, Infinity])(
		'拒绝非法上下文 %s',
		async (context) => {
			const { form, onsubmit } = createDialog()
			setNumber('alias-create-context', context)

			await form.onsubmit()

			expect(onsubmit).not.toHaveBeenCalled()
			expect(form.open).toBe(true)
			expect(renderFields(form)).toContain(t('relay.aliases.form.context_invalid'))
		},
	)
	// Purpose：创建请求必须携带手动选择的 LLM 图标。
	// Scenario：选择 Claude 图标后提交有效表单。
	// Acceptance：请求体中的 llm_icon 为 claude。
	it('提交手动 LLM 图标', async () => {
		const { form, onsubmit } = createDialog()
		seam.pickers.at(-1)!.value = { category: 'llm', name: 'claude' }
		await form.onsubmit()
		expect(onsubmit.mock.calls[0]?.[0].llm_icon).toBe('claude')
	})
})
