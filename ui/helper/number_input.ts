// 原生数字绑定可能给出的不是文本，而是数字或缺失值。
export type NumericInput = string | number | null | undefined

/** 原生的不完整数字以 badInput 暴露空值，而不是真正的空白。 */
export function isBadNumericInput(
	input: Pick<HTMLInputElement, 'validity'> | null | undefined,
): boolean {
	return input?.validity.badInput === true
}

export function isBlankNumericInput(value: unknown): boolean {
	return value === null || value === undefined || (typeof value === 'string' && value.trim() === '')
}

/** 解析完整的小数输入；字段特有的默认值与边界属于编辑器。 */
export function parseNumericInput(value: unknown): number | null {
	if (typeof value === 'number') return Number.isFinite(value) ? value : null
	if (typeof value !== 'string') return null
	const text = value.trim()
	if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(text)) return null
	const parsed = Number(text)
	return Number.isFinite(parsed) ? parsed : null
}
