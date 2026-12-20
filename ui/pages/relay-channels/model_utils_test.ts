import { describe, expect, it } from 'vitest'
import { isMissingModel, keepFetchedModels, mergeFetchedModels } from './model_utils.js'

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
