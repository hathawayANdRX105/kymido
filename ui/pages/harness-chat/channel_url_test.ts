import { describe, expect, it } from 'vitest'
import { compactBaseUrl, truncateLabel } from './channel_url.js'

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

	it('展示省略：超过十个字就截断并补省略号', () => {
		expect(truncateLabel('渠道 1 (26179)')).toBe('渠道 1 (2617…')
		expect(truncateLabel('upstream-1.example')).toBe('upstream-1…')
		expect(truncateLabel('短名')).toBe('短名')
		expect(truncateLabel('1234567890')).toBe('1234567890')
	})
})
