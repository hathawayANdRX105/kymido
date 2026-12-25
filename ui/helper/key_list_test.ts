import { describe, expect, it } from 'vitest'
import { addKeyValue, maskKey, removeKeyValue, sameKeySet, splitKeys } from './key_list.js'

describe('密钥列表纯逻辑', () => {
	// Purpose：与连接字段、渠道弹窗同一套切分规则：行分隔、去空、去重。
	// Scenario：多行文本里带空行与重复项。
	// Acceptance：按行切分、首尾空白去掉、重复归一。
	it('按行切分并去重', () => {
		expect(splitKeys('sk-a\n sk-a \n\nsk-b')).toEqual(['sk-a', 'sk-b'])
		expect(splitKeys('')).toEqual([])
	})

	// Purpose：展示用掩码与服务端 mask_secret 同口径。
	// Scenario：短密钥（≤10）与长密钥。
	// Acceptance：短的全星号，长的保头 6 尾 4。
	it('掩码保头 6 尾 4', () => {
		expect(maskKey('short-key')).toBe('*'.repeat(9))
		expect(maskKey('sk-very-secret-provider-key')).toBe('sk-ver****-key')
	})

	// Purpose：chip 增删是不可变更新，重复添加是幂等的。
	// Scenario：追加已有密钥、删除指定密钥。
	// Acceptance：返回新列表，不改原数组。
	it('增删返回新列表', () => {
		expect(addKeyValue(['a'], 'b')).toEqual(['a', 'b'])
		expect(addKeyValue(['a'], ' a ')).toEqual(['a'])
		expect(removeKeyValue(['a', 'b'], 'a')).toEqual(['b'])
		const source = ['a']
		addKeyValue(source, 'c')
		expect(source).toEqual(['a'])
	})

	// Purpose：「密钥没变就不提交」按集合判定，不被增删顺序影响。
	// Scenario：删除一条又加回（顺序颠倒）；真删一条。
	// Acceptance：同集合返回 true，缺一条返回 false。
	it('集合比较与顺序无关', () => {
		expect(sameKeySet(['a', 'b'], ['b', 'a'])).toBe(true)
		expect(sameKeySet(['a', 'b'], ['a'])).toBe(false)
		expect(sameKeySet([], [])).toBe(true)
	})
})
