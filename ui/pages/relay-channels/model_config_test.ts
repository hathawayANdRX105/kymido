import { describe, expect, it } from 'vitest'
import {
	applyCapabilities,
	applyContextChoice,
	applyEfforts,
	applyOutputChoice,
	choiceForOption,
	configFromEntry,
	contextOptionLabel,
	defaultModelConfig,
	filterFetchedModels,
	modelConfigSummary,
	outputOptionLabel,
	toggleAllCapabilities,
	toggleAllEfforts,
	toggleFetchedModel,
} from './model_config.js'

describe('从渠道模型条目恢复草稿', () => {
	it('保存值覆盖默认值，选项 chip 由保存值反推', () => {
		const config = configFromEntry({
			alias: 'm',
			upstream: 'u',
			context_window: 128000,
			output_max: 16000,
			efforts: ['low', 'max'],
			capabilities: ['text'],
		})
		expect(config.context_window).toBe(128000)
		expect(config.contextChoice).toEqual(['128000'])
		expect(config.output_max).toBe(16000)
		expect(config.outputChoice).toEqual(['16000'])
		expect(config.efforts).toEqual(['low', 'max'])
		expect(config.capabilities).toEqual(['text'])
	})

	it('非选项值回落到自定义，裸字符串用默认值', () => {
		expect(choiceForOption(12345, [64000, 128000])).toBe('custom')
		expect(choiceForOption(128000, [64000, 128000])).toBe('128000')
		const config = configFromEntry({ alias: 'm', context_window: 12345 })
		expect(config.contextChoice).toEqual(['custom'])
		expect(config.outputChoice).toEqual(['64000'])
		const plain = configFromEntry('m')
		expect(plain.context_window).toBe(1000000)
		expect(plain.contextChoice).toEqual(['1000000'])
	})
})

describe('模型参数草稿', () => {
	it('默认值为上下文 1m、输出 64k、思考 max、输入含图片', () => {
		const config = defaultModelConfig()
		expect(config.context_window).toBe(1000000)
		expect(config.output_max).toBe(64000)
		expect(config.efforts).toEqual(['max'])
		expect(config.capabilities).toEqual(['text', 'vision'])
		expect(config.contextChoice).toEqual(['1000000'])
		expect(config.outputChoice).toEqual(['64000'])
		expect(modelConfigSummary(config)).toBe('1m · text · image · max')
	})

	it('每个模型的草稿是独立对象，互不共用', () => {
		const first = defaultModelConfig()
		const second = defaultModelConfig()
		applyContextChoice(first, ['256000'])
		applyEfforts(first, ['low'])
		expect(second.context_window).toBe(1000000)
		expect(second.contextChoice).toEqual(['1000000'])
		expect(second.efforts).toEqual(['max'])
		expect(first.context_window).toBe(256000)
	})
})

describe('上下文/输出单选与取消', () => {
	it('点击选项选中并更新数值', () => {
		const config = defaultModelConfig()
		applyContextChoice(config, ['256000'])
		expect(config.contextChoice).toEqual(['256000'])
		expect(config.context_window).toBe(256000)
		applyOutputChoice(config, ['16000'])
		expect(config.outputChoice).toEqual(['16000'])
		expect(config.output_max).toBe(16000)
	})

	it('再次点击当前选项时取消选中，并保留已选数值', () => {
		const config = defaultModelConfig()
		applyContextChoice(config, ['256000'])
		applyContextChoice(config, [])
		expect(config.contextChoice).toEqual([])
		expect(config.context_window).toBe(256000)
		applyOutputChoice(config, ['16000'])
		applyOutputChoice(config, [])
		expect(config.outputChoice).toEqual([])
		expect(config.output_max).toBe(16000)
	})

	it('多选结果只保留第一项，自定义选项不改写数值', () => {
		const config = defaultModelConfig()
		applyContextChoice(config, ['128000', '256000'])
		expect(config.contextChoice).toEqual(['128000'])
		expect(config.context_window).toBe(128000)
		applyContextChoice(config, ['custom'])
		expect(config.contextChoice).toEqual(['custom'])
		expect(config.context_window).toBe(128000)
	})
})

describe('推理强度与输入类型', () => {
	it('清空时回落默认值', () => {
		const config = defaultModelConfig()
		applyEfforts(config, [])
		expect(config.efforts).toEqual(['max'])
		applyCapabilities(config, [])
		expect(config.capabilities).toEqual(['text'])
	})

	it('全选在全部与单项之间切换', () => {
		const config = defaultModelConfig()
		toggleAllEfforts(config)
		expect(config.efforts).toEqual(['low', 'medium', 'high', 'xhigh', 'max'])
		toggleAllEfforts(config)
		expect(config.efforts).toEqual(['low'])
		// 默认已选中全部输入类型，第一次全选按钮会收起到首项，再点恢复全部。
		toggleAllCapabilities(config)
		expect(config.capabilities).toEqual(['text'])
		toggleAllCapabilities(config)
		expect(config.capabilities).toEqual(['text', 'vision'])
	})
})

describe('选项文案与上游筛选', () => {
	it('上下文与输出选项文案', () => {
		expect(contextOptionLabel(1000000)).toBe('1m')
		expect(contextOptionLabel(1020000)).toBe('1.02m')
		expect(contextOptionLabel(64000)).toBe('64k')
		expect(outputOptionLabel(64000)).toBe('64k')
		expect(outputOptionLabel(3620)).toBe('3.62k')
	})

	it('按名称子串筛选上游模型（不区分大小写）', () => {
		const models = ['gpt-4o', 'GPT-4o-mini', 'claude-3-5-sonnet']
		expect(filterFetchedModels(models, 'gpt')).toEqual(['gpt-4o', 'GPT-4o-mini'])
		expect(filterFetchedModels(models, '  SONNET ')).toEqual(['claude-3-5-sonnet'])
		expect(filterFetchedModels(models, '')).toEqual(models)
		expect(filterFetchedModels(models, 'missing')).toEqual([])
	})

	it('点击上游模型列表项：未选的追加，已选的移除', () => {
		expect(toggleFetchedModel([], 'gpt-4o')).toEqual(['gpt-4o'])
		expect(toggleFetchedModel(['gpt-4o', 'claude'], 'gpt-4o')).toEqual(['claude'])
		expect(toggleFetchedModel(['gpt-4o'], 'new-model')).toEqual(['gpt-4o', 'new-model'])
	})
})
