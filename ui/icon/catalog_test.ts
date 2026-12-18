import { describe, expect, it } from 'vitest'
import { ICON_CATALOG, ICON_NAMES, filterIconCatalog, parseLlmIconName } from './catalog.js'
import { LLM_ICON_TABLE, MODEL_ICON_TABLE, MODEL_MARKS, VENDOR_ICON_TABLE } from './llm/registry.js'
import { VENDOR_MARKS, isMonoMark } from './llm/brand_marks.js'
import { modelIcon } from './llm/model_icon.js'

describe('图标目录搜索与模型图标回退', () => {
	it('把筛选按钮图标注册到动作目录', () => {
		expect(ICON_NAMES.filter).toBe(true)
		expect(filterIconCatalog('filter', 'action').map((icon) => icon.name)).toContain('filter')
	})

	it('忽略大小写并按模型名称匹配', () => {
		expect(filterIconCatalog('GPT', 'llm').map((icon) => icon.name)).toContain('gpt')
	})

	it('OpenAI 与 GPT 是同一资产，选择器只保留 GPT', () => {
		expect(parseLlmIconName('openai')).toBe('gpt')
		expect(filterIconCatalog('openai', 'llm').map((icon) => icon.name)).toEqual(['gpt'])
		expect(LLM_ICON_TABLE.some((entry) => entry.key === 'openai')).toBe(false)
		expect(modelIcon(null, 'unknown-model', 'OpenAI')).toBe('gpt')
	})

	it('小米模型优先使用 MiMo 标记', () => {
		expect(parseLlmIconName('mimo')).toBe('mimo')
		expect(modelIcon(null, 'mimo-v2')).toBe('mimo')
		expect(modelIcon(null, 'unknown-model', 'Xiaomi')).toBe('mimo')
	})
	it('普通 AI 字形只归 action，不进入 LLM 图标族', () => {
		expect(filterIconCatalog('brain', 'llm')).toEqual([])
		expect(filterIconCatalog('brain', 'action').map((icon) => icon.name)).toContain('brain')
	})

	it('组合匹配多个检索词并按分类过滤', () => {
		expect(filterIconCatalog('法国 mistral', 'llm').map((icon) => icon.name)).toEqual(['mistral'])
	})

	it('按中文别名匹配同分类图标', () => {
		expect(filterIconCatalog('活动', 'navigation').map((icon) => icon.name)).toEqual(['activity'])
	})

	it('搜索模型名称和提供方别名时模型标记排在前面', () => {
		expect(filterIconCatalog('chatgpt', 'llm').map((icon) => icon.name)).toEqual(['gpt'])
		expect(filterIconCatalog('anthropic', 'llm').map((icon) => icon.name)).toEqual(['claude'])
		expect(filterIconCatalog('nvidia', 'llm').map((icon) => icon.name)).toContain('nvidia')
	})

	it('无匹配时返回空列表', () => {
		expect(filterIconCatalog('no-such-icon')).toEqual([])
	})

	it('只接受目录中的 LLM 图标名称', () => {
		expect(parseLlmIconName(' CLAUDE ')).toBe('claude')
		expect(parseLlmIconName('brain-circuit')).toBeNull()
		expect(parseLlmIconName('none')).toBe('none')
		expect(parseLlmIconName(' OPENAI ')).toBe('gpt')
		expect(parseLlmIconName('trash-2')).toBeNull()
		expect(parseLlmIconName(null)).toBeNull()
		expect(modelIcon('deepseek')).toBe('deepseek')
		expect(modelIcon(null, 'claude-sonnet-4-5')).toBe('claude')
		expect(modelIcon(null, 'qwen2.5-coder')).toBe('qwen')
		expect(modelIcon(null, 'mystery-model')).toBe('none')
		expect(modelIcon('deepseek', 'gpt-4o')).toBe('deepseek')
		expect(modelIcon(null, 'gpt-4.1', 'Anthropic')).toBe('gpt')
		expect(modelIcon(null, 'glm-4', '智谱')).toBe('glm')
		expect(parseLlmIconName('chatglm')).toBeNull()
		expect(parseLlmIconName('zhipu')).toBe('glm')
		expect(filterIconCatalog('chatglm', 'llm')).toEqual([])
		expect(modelIcon(null, 'unknown-model', 'Nvidia')).toBe('nvidia')
		expect(modelIcon(null, 'unknown-model', '智谱')).toBe('glm')
		expect(modelIcon(null, 'unknown-model', 'GiteeAI')).toBe('giteeai')
		expect(modelIcon(null)).toBe('none')
		expect(modelIcon('trash-2')).toBe('none')
	})

	it('单色厂商标记随主题变色，彩色标记保留品牌色', () => {
		expect(isMonoMark(VENDOR_MARKS.openai)).toBe(true)
		expect(isMonoMark(VENDOR_MARKS.ibm)).toBe(true)
		expect(isMonoMark(VENDOR_MARKS.aws)).toBe(false)
		expect(isMonoMark(VENDOR_MARKS.nvidia)).toBe(false)
		expect(isMonoMark(MODEL_MARKS.gpt)).toBe(true)
		expect(isMonoMark(MODEL_MARKS.claude)).toBe(false)
	})

	it('母品牌厂商项归一到已有模型项，不再重复展示', () => {
		const duplicates: Array<[string, string]> = [
			['google', 'gemini'],
			['xiaomi', 'mimo'],
			['anthropic', 'claude'],
			['tencent', 'hunyuan'],
			['zhipu', 'glm'],
			['bytedance', 'doubao'],
			['baidu', 'wenxin'],
		]
		for (const [vendor, model] of duplicates) {
			expect(parseLlmIconName(vendor)).toBe(model)
			expect(LLM_ICON_TABLE.some((entry) => entry.key === vendor)).toBe(false)
		}
	})

	it('LLM 图标按标签字母顺序排列且不区分大小写', () => {
		const labels = ICON_CATALOG.filter((entry) => entry.category === 'llm').map(
			(entry) => entry.label,
		)
		expect(labels).toEqual(
			[...labels].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' })),
		)
	})

	it('无 LLM 产品线的厂商不进入 LLM 图标族', () => {
		const excluded = ['apple', 'groq', 'midjourney', 'together']
		const retained = ['bfl', 'giteeai', 'huggingface', 'openrouter']
		for (const key of retained) {
			expect(VENDOR_ICON_TABLE.find((entry) => entry.key === key)?.note).toBeTruthy()
		}
		expect(VENDOR_ICON_TABLE.some((entry) => excluded.includes(entry.key))).toBe(false)
		expect(LLM_ICON_TABLE.some((entry) => excluded.includes(entry.key))).toBe(false)
	})

	it('登记表覆盖全部资产且模型项具备唯一厂商与型号', () => {
		expect(MODEL_ICON_TABLE.map((entry) => entry.key).sort()).toEqual(
			Object.keys(MODEL_MARKS).sort(),
		)
		expect(VENDOR_ICON_TABLE.map((entry) => entry.key).sort()).toEqual(
			Object.keys(VENDOR_MARKS).sort(),
		)
		const pairs: Record<string, number> = {}
		for (const entry of MODEL_ICON_TABLE) {
			expect(entry.vendor.length).toBeGreaterThan(0)
			expect(entry.model.length).toBeGreaterThan(0)
			expect(Object.hasOwn(VENDOR_MARKS, entry.vendor)).toBe(true)
			const pair = `${entry.vendor}:${entry.model}`
			pairs[pair] = (pairs[pair] ?? 0) + 1
		}
		expect(Object.values(pairs).every((count) => count === 1)).toBe(true)

		const paths = (mark: string) =>
			[...mark.matchAll(/<path[^>]*\bd="([^"]+)"/g)].map((match) => match[1]).join('|')
		for (const entry of VENDOR_ICON_TABLE) {
			expect(VENDOR_MARKS[entry.key]).toContain('<svg')
			if (entry.duplicateOf) expect(Object.hasOwn(MODEL_MARKS, entry.duplicateOf)).toBe(true)
			const sameAsset = MODEL_ICON_TABLE.find(
				(model) => paths(MODEL_MARKS[model.key]) === paths(VENDOR_MARKS[entry.key]),
			)
			if (sameAsset) expect(entry.duplicateOf ?? entry.key).toBe(sameAsset.key)
		}

		const catalogNames = ICON_CATALOG.filter((icon) => icon.category === 'llm').map(
			(icon) => icon.name,
		)
		const keyCounts: Record<string, number> = {}
		for (const key of catalogNames) {
			const normalized = key.toLowerCase()
			keyCounts[normalized] = (keyCounts[normalized] ?? 0) + 1
		}
		expect(Object.values(keyCounts).every((count) => count === 1)).toBe(true)
		expect([...catalogNames].sort()).toEqual(LLM_ICON_TABLE.map((entry) => entry.key).sort())
		expect(catalogNames).toEqual(
			expect.arrayContaining(['nvidia', 'wenxin', 'command', 'giteeai', 'doubao', 'mimo']),
		)
	})
})
