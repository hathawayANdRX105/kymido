import { describe, expect, it } from 'vitest'
import { compactBaseUrl } from './channel_url.js'

describe('渠道卡片短地址', () => {
	it('忽略协议、常见顶级域与版本段', () => {
		expect(compactBaseUrl('https://upstream-1.example.com/v1')).toBe('upstream-1.example')
		expect(compactBaseUrl('http://api.openai.com/v1/chat/completions')).toBe('api.openai/chat/completions')
		expect(compactBaseUrl('https://openrouter.ai/api/v1')).toBe('openrouter/api')
		expect(compactBaseUrl('https://gateway.example.org/v2beta')).toBe('gateway.example')
	})

	it('没有 v1 段的地址同样可解析，IP 与端口保持原样', () => {
		expect(compactBaseUrl('https://example.com')).toBe('example')
		expect(compactBaseUrl('https://foo.bar/v1/')).toBe('foo.bar')
		expect(compactBaseUrl('http://127.0.0.1:8080/v1')).toBe('127.0.0.1:8080')
		expect(compactBaseUrl('')).toBe('')
	})
})
