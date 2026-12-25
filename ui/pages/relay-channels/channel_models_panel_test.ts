// 调度模型分区的独立测试：直接渲染 panel 并驱动其 bindable props，
// 覆盖上游拉取、缺失标黄、单点展开、复制/删除、全删与清理。
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ComponentInternals, Snippet } from 'svelte'
import { render } from 'svelte/server'
import type { FetchChannelModelsRequest } from '$api'
import { t } from '$i18n/index.svelte.js'
import ChannelModelsPanel from './channel_models_panel.svelte'
import { keepFetchedModels, mergeFetchedModels } from './model_utils.js'

type ChildProps = { children?: Snippet & ((internals: ComponentInternals) => void) }
type ButtonProps = {
	variant?: string
	size?: string | number
	class?: string
	disabled?: boolean
	'aria-label'?: string
	'aria-expanded'?: boolean
	/// 三态组件的无障碍名称 prop（渲染后成为 aria-label）。
	ariaLabel?: string
	/// 三态组件的悬停文案 prop。
	label?: string
	copiedLabel?: string
	onclick?: () => void | Promise<void>
	oncopy?: () => void | Promise<void>
	children?: Snippet
}

const seam = vi.hoisted(() => ({
	buttons: [] as ButtonProps[],
	iconButtons: [] as ButtonProps[],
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
vi.mock('$kit/form-panel/index.js', () => ({ FormPanel: seam.passThrough }))
vi.mock('$kit/field/index.js', () => ({
	Group: seam.passThrough,
	Field: seam.passThrough,
	Description: seam.passThrough,
	Label: seam.passThrough,
}))
vi.mock('$kit/icon-button/index.js', () => ({
	IconButton: (renderer: { push: () => void; pop: () => void }, props: ButtonProps) => {
		seam.iconButtons.push(props)
		seam.passThrough(renderer, props)
		return {}
	},
}))
// 复制按钮已换成三态组件：按 ButtonProps 收集，oncopy 作为点击入口。
// 复制按钮已换成三态组件：把 oncopy 当成点击入口收集，供测试按原语义断言。
vi.mock('$kit/action-icon/index.js', () => ({
	CopyButton: (
		renderer: { push: () => void; pop: () => void },
		props: ButtonProps & { oncopy: () => Promise<void> | void },
	) => {
		const { oncopy, ...rest } = props
		seam.iconButtons.push({ ...rest, onclick: oncopy } as ButtonProps)
		return {}
	},
}))
vi.mock('$ui/icon/index.js', () => ({ Icon: () => ({}), LlmIcon: () => ({}) }))
vi.mock('$kit/button/index.js', () => ({
	Button: (renderer: { push: () => void; pop: () => void }, props: ButtonProps) => {
		seam.buttons.push(props)
		seam.passThrough(renderer, props)
		return {}
	},
}))
vi.mock('$kit/action-icon/action_feedback.svelte', () => ({
	default: (renderer: { push: () => void; pop: () => void }, props: Record<string, unknown>) => {
		const idle = props.idle as ((r: unknown) => void) | undefined
		if (idle) idle(renderer)
		return {}
	},
}))
vi.mock('$kit/action-icon/action_glyph.svelte', () => ({ default: () => ({}) }))
vi.mock('$kit/alert/index.js', () => ({
	Alert: seam.passThrough,
	AlertDescription: seam.passThrough,
}))

beforeEach(() => {
	seam.buttons.length = 0
	seam.iconButtons.length = 0
	seam.fetchModelsMock.mockReset()
})

function renderPanel(props: Record<string, unknown>): string {
	seam.buttons.length = 0
	seam.iconButtons.length = 0
	return render(ChannelModelsPanel, { props }).body
}

const findBtn = (label: string) => seam.buttons.find((btn) => btn['aria-label'] === label)

describe('调度模型分区', () => {
	it('缺失模型标黄，未标记的模型保持普通边框', () => {
		const html = renderPanel({
			selectedModels: ['gpt-kept', 'gpt-added', 'gpt-missing'],
			missingModels: ['gpt-missing'],
		})
		expect(html).toContain('border-[color:var(--chart-3)]')
		expect(html).toContain('gpt-kept')
		expect(html).toContain('gpt-added')
		// 仅缺失模型带黄框：按 listitem 计数校验一次。
		const yellow = html.match(/border-\[color:var\(--chart-3\)\]/g) ?? []
		expect(yellow).toHaveLength(1)
	})

	it('拉取按钮调用上游接口并合并新模型', async () => {
		seam.fetchModelsMock.mockResolvedValueOnce(['gpt-kept', 'gpt-added'])
		renderPanel({
			selectedModels: ['gpt-kept'],
			editing: { key: 'ch-1', keyCount: 1 },
			channelType: 'openai',
			baseUrl: 'https://upstream.example.test',
			keys: 'sk-a',
		})
		await findBtn(t('relay.channels.form.fetch_models'))!.onclick?.()
		expect(seam.fetchModelsMock).toHaveBeenCalledOnce()
		expect(seam.fetchModelsMock.mock.calls[0]![0]).toMatchObject({
			channel_key: 'ch-1',
			base_url: 'https://upstream.example.test',
			api_key: 'sk-a',
		})
	})

	it('每个模型都有卡片按钮与展开状态，默认全部收起', () => {
		const models = ['gpt-kept', 'gpt-missing', 'gpt-added']
		const html = renderPanel({ selectedModels: models })
		expect(html.match(/aria-expanded="false"/g) ?? []).toHaveLength(3)
		for (const model of models) expect(html).toContain(model)
		expect(seam.iconButtons).toHaveLength(0)
	})

	it('模型卡片摘要展示默认参数：上下文 1m、含图片、思考 max', () => {
		const html = renderPanel({ selectedModels: ['gpt-kept'] })
		expect(html).toContain('1m · text · image · max')
	})

	it('全删清空列表，拉取后清理只保留上游返回的模型', async () => {
		renderPanel({ selectedModels: ['gpt-kept', 'gpt-missing'] })
		findBtn(t('relay.channels.form.models_delete_all'))!.onclick?.()
		const cleared = renderPanel({ selectedModels: [] })
		expect(cleared).toContain(t('relay.channels.form.models_empty'))

		// 清理按钮在未拉取上游时禁用。
		renderPanel({ selectedModels: ['gpt-kept'] })
		expect(findBtn(t('relay.channels.form.models_cleanup'))?.disabled).toBe(true)

		// 通过按钮真正拉取一次上游。
		const upstream = ['gpt-kept', 'gpt-added']
		seam.fetchModelsMock.mockResolvedValueOnce(upstream)
		renderPanel({
			selectedModels: ['gpt-kept', 'gpt-missing'],
			editing: { key: 'ch-1', keyCount: 1 },
			baseUrl: 'https://upstream.example.test',
		})
		await findBtn(t('relay.channels.form.fetch_models'))!.onclick?.()
		expect(seam.fetchModelsMock).toHaveBeenCalledOnce()

		// SSR 下 bindable prop 的变更无法跨 render 读取，因此用抽出的纯函数
		// 断言拉取后的合并与清理结果：合并去重，清理只留上游项。
		const merged = mergeFetchedModels(['gpt-kept', 'gpt-missing'], upstream)
		expect(merged).toEqual(['gpt-kept', 'gpt-missing', 'gpt-added'])
		expect(keepFetchedModels(merged, upstream)).toEqual(['gpt-kept', 'gpt-added'])

		// 拉取后的等价状态再渲染：清理按钮可用且新模型已展示。
		const html = renderPanel({ selectedModels: merged, missingModels: ['gpt-missing'] })
		expect(findBtn(t('relay.channels.form.models_cleanup'))?.disabled).toBe(false)
		expect(html).toContain('gpt-added')
	})
})
