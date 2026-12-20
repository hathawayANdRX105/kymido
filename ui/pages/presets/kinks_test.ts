import { describe, expect, it } from 'vitest'
import { PRESET_KINDS, presetKind } from './kinks.js'

describe('预设种类注册表', () => {
	it('每种预设都带唯一 kind 与完整的展示元数据', () => {
		const kinds = PRESET_KINDS.map((entry) => entry.kind)
		expect(new Set(kinds).size).toBe(kinds.length)
		for (const entry of PRESET_KINDS) {
			expect(entry.labelKey).toMatch(/^relay\.presets\.kind\./)
			expect(['text', 'headers', 'json', 'options']).toContain(entry.format)
			expect(['replace', 'merge', 'load']).toContain(entry.apply)
			expect(entry.icon).toBeTruthy()
		}
	})

	it('presetKind 查已知种类，未知返回 undefined', () => {
		expect(presetKind('channels.headers')).toMatchObject({ format: 'headers', apply: 'merge' })
		expect(presetKind('aliases.routing')).toMatchObject({ format: 'json', apply: 'load' })
		expect(presetKind('nope')).toBeUndefined()
	})
})
