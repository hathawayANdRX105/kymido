import { describe, expect, it } from 'vitest'
import {
	isBadNumericInput,
	isBlankNumericInput,
	parseNumericInput,
	type NumericInput,
} from './number_input.js'

describe('整数值输入的解析', () => {
	// Purpose：原生非法文本与真正空白的输入框都取 null 值，但有效性不同。
	// Scenario：部分指数输入会置位 badInput，而清晰/缺失的输入框不会。
	// Acceptance：只有真实存在的原生 badInput 标记才会拒绝可选的默认路径。
	it('区分原生 badInput 与真正空白的输入框', () => {
		expect(isBadNumericInput({ validity: { badInput: true } } as HTMLInputElement)).toBe(true)
		expect(isBadNumericInput({ validity: { badInput: false } } as HTMLInputElement)).toBe(false)
		expect(isBadNumericInput(null)).toBe(false)
		expect(isBadNumericInput(undefined)).toBe(false)
	})
	// Purpose：原生缺失值必须与畸形输入和合法零值保持可区分。
	// Scenario：数字绑定提供 null/undefined、空白文本、零或非数值。
	// Acceptance：只有不存在的值与仅含空白字符的字符串被归类为空白。
	it.each([null, undefined, '', ' \t\n '])('识别空白输入 %s', (value: NumericInput) => {
		expect(isBlankNumericInput(value)).toBe(true)
		expect(parseNumericInput(value)).toBeNull()
	})
	it.each([
		{ value: 0 },
		{ value: '0' },
		{ value: -1.25 },
		{ value: 'invalid' },
		{ value: false },
		{ value: [] },
		{ value: {} },
		{ value: Number.NaN },
	])('不把 $value 判定为空白', ({ value }) => {
		expect(isBlankNumericInput(value)).toBe(false)
	})

	// Purpose：解析必须完整保留有限小数值，不施加编辑器专属的边界。
	// Scenario：字符串与原生输入包含零、小数、带符号小数、指数与大数值。
	// Acceptance：完整数值得以保留，包括某个整数编辑器后续会拒绝的值。
	it.each([
		['0', 0],
		[' -12.5 ', -12.5],
		['+1.2345', 1.2345],
		['.001', 0.001],
		['1.', 1],
		['1e3', 1000],
		['-2E-3', -0.002],
		['1e308', 1e308],
		[0, 0],
		[-0, -0],
		[1.2345, 1.2345],
		[Number.MIN_VALUE, Number.MIN_VALUE],
		[Number.MAX_VALUE, Number.MAX_VALUE],
		[2_147_483_648, 2_147_483_648],
	])('完整保留有限数值输入 %s', (value, expected) => {
		expect(parseNumericInput(value)).toBe(expected)
	})

	// Purpose：前缀解析与隐式对象强制转换绝不能把无效输入变成合法请求。
	// Scenario：畸形小数、溢出、非有限数以及非字符串/非数值抵达接合处。
	// Acceptance：每个无效的完整值都被拒绝，而不是截断、取默认值或强制转换。
	it.each([
		{ value: '12.5invalid' },
		{ value: '1e' },
		{ value: '1e+' },
		{ value: '1e309' },
		{ value: '3,000' },
		{ value: '1 2' },
		{ value: '0x10' },
		{ value: '--1' },
		{ value: '1.2.3' },
		{ value: '3e2x' },
		{ value: '.' },
		{ value: 'NaN' },
		{ value: 'Infinity' },
		{ value: '-Infinity' },
		{ value: Number.NaN },
		{ value: Number.POSITIVE_INFINITY },
		{ value: Number.NEGATIVE_INFINITY },
		{ value: true },
		{ value: [] },
		{ value: { toString: () => '12' } },
		{ value: 12n },
		{ value: Symbol('number') },
	])('拒绝无效的整数值输入 $value', ({ value }) => {
		expect(parseNumericInput(value)).toBeNull()
	})
})
