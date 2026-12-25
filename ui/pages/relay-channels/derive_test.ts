import { describe, expect, it } from 'vitest'
import { deriveChannelName, uniqueChannelName } from './derive.js'

describe('渠道名自动推导', () => {
	// Purpose：新建/粘贴渠道时名称从 URL 推导，与渠道卡片短地址同一口径。
	// Scenario：常见 API 网关地址与自定义子域。
	// Acceptance：https://upstream-1.example.com/v1 → upstream-1.example；IP 原样保留；空 URL 返回 null。
	it('从 URL 推导名字：紧凑主机名（去协议/常见 TLD/版本段）', () => {
		expect(deriveChannelName('https://upstream-1.example.com/v1')).toBe('upstream-1.example')
		expect(deriveChannelName('https://api.deepseek.com/v1')).toBe('api.deepseek')
		expect(deriveChannelName('https://api.openai.com/v1')).toBe('api.openai')
		expect(deriveChannelName('https://openrouter.ai/api/v1')).toBe('openrouter')
		expect(deriveChannelName('http://127.0.0.1:8080/v1')).toBe('127.0.0.1:8080')
		expect(deriveChannelName('https://myrelay.example.com')).toBe('myrelay.example')
		expect(deriveChannelName('')).toBeNull()
		expect(deriveChannelName('   ')).toBeNull()
	})

	// Purpose：单标签主机与端口组合也能出名字。
	// Scenario：localhost:3000 与纯主机名。
	// Acceptance：端口保留在名字里、单标签原样保留。
	it('单标签主机与端口', () => {
		expect(deriveChannelName('http://localhost:3000/v1')).toBe('localhost:3000')
		expect(deriveChannelName('http://relaybox')).toBe('relaybox')
	})
})

describe('渠道名重名自增', () => {
	// Purpose：多个渠道同域名时名称不冲突，自增编号。
	// Scenario：已存在同名 / 同名 2 / 大小写不同的同名。
	// Acceptance：依次取 base、base 2、base 3。
	it('重名时自增编号', () => {
		expect(uniqueChannelName('upstream-1.example', [])).toBe('upstream-1.example')
		expect(uniqueChannelName('upstream-1.example', ['upstream-1.example'])).toBe('upstream-1.example 2')
		expect(uniqueChannelName('upstream-1.example', ['upstream-1.example', 'upstream-1.example 2'])).toBe(
			'upstream-1.example 3',
		)
		expect(uniqueChannelName('Upstream-1.example', ['upstream-1.example'])).toBe('Upstream-1.example 2')
		expect(uniqueChannelName('a', ['other'])).toBe('a')
	})
})
