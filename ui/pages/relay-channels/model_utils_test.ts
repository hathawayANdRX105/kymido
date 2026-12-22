import { describe, expect, it } from 'vitest'
import {
	MODEL_CONFIG_DEFAULTS,
	MODEL_CONTEXT_OPTIONS,
	MODEL_EFFORT_LEVELS,
	MODEL_OUTPUT_OPTIONS,
	isMissingModel,
	keepFetchedModels,
	mergeFetchedModels,
} from './model_utils.js'

describe('缺失模型判断', () => {
	it('外部指定的缺失集合优先于本地拉取结果', () => {
		expect(isMissingModel('a', ['a'], false, [])).toBe(true)
		expect(isMissingModel('b', ['a'], true, ['a', 'b'])).toBe(false)
	})

	it('未拉取时不把任何模型标为缺失', () => {
		expect(isMissingModel('a', null, false, [])).toBe(false)
	})

	it('拉取后只标记不在上游的模型', () => {
		expect(isMissingModel('a', null, true, ['a', 'b'])).toBe(false)
		expect(isMissingModel('c', null, true, ['a', 'b'])).toBe(true)
	})
})

describe('上游结果合并', () => {
	it('保留已选顺序并去重追加新模型', () => {
		expect(mergeFetchedModels(['b', 'a'], ['a', 'c', 'b', 'd'])).toEqual(['b', 'a', 'c', 'd'])
	})

	it('空上游不改变已选列表', () => {
		expect(mergeFetchedModels(['a'], [])).toEqual(['a'])
	})
})

describe('清理缺失模型', () => {
	it('只保留上游返回的项并保持原顺序', () => {
		expect(keepFetchedModels(['kept', 'missing', 'also-kept'], ['also-kept', 'kept'])).toEqual([
			'kept',
			'also-kept',
		])
	})

	it('上游为空时清空全部', () => {
		expect(keepFetchedModels(['a', 'b'], [])).toEqual([])
	})
})

describe('模型参数选项与默认值', () => {
	it('输出选项包含 64k，上下文选项包含 1m，思考档位不含 ultra', () => {
		expect(MODEL_OUTPUT_OPTIONS).toContain(64000)
		expect(MODEL_CONTEXT_OPTIONS).toContain(1000000)
		expect(MODEL_EFFORT_LEVELS).not.toContain('ultra')
		expect(MODEL_EFFORT_LEVELS[MODEL_EFFORT_LEVELS.length - 1]).toBe('max')
	})

	it('默认值为上下文 1m、输出 64k、思考 max、输入含图片', () => {
		expect(MODEL_CONFIG_DEFAULTS).toEqual({
			context_window: 1000000,
			output_max: 64000,
			efforts: ['max'],
			capabilities: ['text', 'vision'],
		})
	})
})
