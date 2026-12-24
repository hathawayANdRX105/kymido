import { describe, expect, it } from 'vitest'
import samples from './parity_samples.json'
import { estimateTokens } from './token_estimate.js'

// 与后端 views._estimate_tokens 共用同一张样例表（tests/g3_router 同文件断言）。
const TOKEN_SAMPLES = samples.token_samples.map(({ text, tokens }) => [text, tokens] as const)

describe('思考 token 估算（与后端同口径）', () => {
	it.each(TOKEN_SAMPLES)('「%s」→ %i', (text, expected) => {
		expect(estimateTokens(text)).toBe(expected)
	})
})
