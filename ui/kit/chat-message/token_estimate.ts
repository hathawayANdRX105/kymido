// 思考 token 估算：与后端 views._estimate_tokens 同口径（CJK 逐字、其余约 4:1）。
// 改口径必须两边同步；两侧测试共用同一张样例表 parity_samples.json。
export function estimateTokens(value: string): number {
	let cjk = 0
	let other = 0
	for (const char of value.trim()) {
		const code = char.codePointAt(0) ?? 0
		if ((code >= 0x3400 && code <= 0x9fff) || (code >= 0xf900 && code <= 0xfaff)) cjk += 1
		else other += 1
	}
	return cjk + Math.ceil(other / 4)
}
