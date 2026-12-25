import { describe, expect, it } from 'vitest'
import { matchHeaderPreset, parsePresetHeaders, presetHeaderRows } from './preset_headers.js'

describe('请求头预设文本解析', () => {
	it('解析 JSON 对象，丢弃非字符串值与空键', () => {
		expect(parsePresetHeaders('{"User-Agent":"x","N":1,"":"y"}')).toEqual({ 'User-Agent': 'x' })
		expect(parsePresetHeaders('bad')).toEqual({})
		expect(parsePresetHeaders('[]')).toEqual({})
	})

	// Purpose：编辑已有渠道时，头部预设按钮要能对应当前行的内容。
	// Scenario：行内容与某个预设一致（头名字大小写不同也算一致）。
	// Acceptance：返回该预设 key；不同则 null。
	it('当前行匹配预设（名字大小写不敏感）', () => {
		const presets = [
			{ key: 'k', headers: '{}' },
			{ key: 'c', headers: '{"user-agent":"claude-cli/2.1.292","x-app":"cli"}' },
		]
		expect(matchHeaderPreset(presets, [])).toBe('k')
		expect(
			matchHeaderPreset(presets, [
				{ name: 'User-Agent', value: 'claude-cli/2.1.292' },
				{ name: 'X-App', value: 'cli' },
			]),
		).toBe('c')
		expect(matchHeaderPreset(presets, [{ name: 'User-Agent', value: 'other' }])).toBeNull()
	})

	// Purpose：点预设是「替换」语义：预设内容换成行；空对象 = 清空自定义头（回到默认）。
	// Scenario：选中 Claude Code / 默认预设。
	// Acceptance：行等于预设条目；{} 得到空数组。
	it('预设转行是替换语义，空对象清空', () => {
		expect(presetHeaderRows('{"user-agent":"claude-cli/2.1.292","x-app":"cli"}')).toEqual([
			{ name: 'user-agent', value: 'claude-cli/2.1.292' },
			{ name: 'x-app', value: 'cli' },
		])
		expect(presetHeaderRows('{}')).toEqual([])
		expect(presetHeaderRows('bad')).toEqual([])
	})
})
