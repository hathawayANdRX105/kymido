import { describe, expect, it } from 'vitest'
import { parseUpstreamText, stripChinese } from './upstream_paste_parse.js'

describe('粘贴解析上游配置', () => {
	// Purpose：无分隔长串（URL 与密钥首尾相贴）也要能拆开，且 URL 取最后一个。
	// Scenario：用户给的一大串拼接文本，含两个不同 URL 与一个 sk- 密钥。
	// Acceptance：按 URL 头与密钥前缀切分；URL 保留最后一次出现，密钥完整保留。
	it('解析无分隔长串：URL 取最后一次出现，sk- 密钥完整切出', () => {
		const parsed = parseUpstreamText(
			'https://upstream-1.example.com/v1https://apifuli.comsk-2ac7ec5ba77eeaab6ddb72373b6882b8700da85ee494adf2a99f63e6fb928438https://apifuli.com',
		)
		expect(parsed.url).toBe('https://apifuli.com')
		expect(parsed.keys).toEqual([
			'sk-2ac7ec5ba77eeaab6ddb72373b6882b8700da85ee494adf2a99f63e6fb928438',
		])
	})

	// Purpose：http（无 SSL）与 https 都要能当划分点。
	// Scenario：文本里是 http:// 开头的内网地址。
	// Acceptance：URL 被切出且协议头原样保留。
	it('同时支持 http 与 https 开头的 URL', () => {
		expect(parseUpstreamText('http://inner.example.com/v1').url).toBe('http://inner.example.com/v1')
		expect(parseUpstreamText('https://a.com/v1').url).toBe('https://a.com/v1')
	})

	// Purpose：带说明文字的常规粘贴同样可解析。
	// Scenario：一段含中文说明的配置文本里带一个 URL 与两个 sk- 密钥。
	// Acceptance：URL 整体命中且不再被当作密钥，密钥按出现序去重。
	it('从混合文本解析 URL 与密钥且 URL 不重复入密钥', () => {
		const parsed = parseUpstreamText(
			'渠道配置如下：\nBase URL: https://api.openai.com/v1\n密钥一 sk-alpha123456\n密钥二 sk-beta-987654\nhttps://api.openai.com/v1 再重复一次',
		)
		expect(parsed.url).toBe('https://api.openai.com/v1')
		expect(parsed.keys).toEqual(['sk-alpha123456', 'sk-beta-987654'])
	})

	// Purpose：无 URL 头、无已知密钥前缀的普通英文不是密钥。
	// Scenario：文本里只有普通英文单词。
	// Acceptance：不产出 URL，也不产出伪密钥。
	it('忽略普通英文单词并在无划分点时返回空', () => {
		const parsed = parseUpstreamText('openai chat api gateway demo')
		expect(parsed.url).toBe('')
		expect(parsed.keys).toEqual([])
	})

	// Purpose：行内密钥可含空格，粘贴导入不得截断。
	// Scenario：chunk 内密钥带内部空格，后跟中文说明。
	// Acceptance：密钥整段保留（去中文后 trim），不被按空白切断。
	it('粘贴导入保留含空格的密钥', () => {
		const parsed = parseUpstreamText('密钥 sk-gamma delta 说明文字')
		expect(parsed.url).toBe('')
		expect(parsed.keys).toEqual(['sk-gamma delta'])
	})

	// Purpose：其他厂商前缀（硬编码词表）同样按边界切分。
	// Scenario：GitHub ghp_ 与 Google AIza 前缀密钥混在无分隔串里。
	// Acceptance：两个密钥都被完整切出。
	it('按硬编码前缀切出其他厂商密钥', () => {
		const parsed = parseUpstreamText('ghp_A1b2C3d4E5f6G7h8AIzaSyA1b2C3d4E5f6G7h8I9j0K1l2')
		expect(parsed.url).toBe('')
		expect(parsed.keys).toEqual(['ghp_A1b2C3d4E5f6G7h8', 'AIzaSyA1b2C3d4E5f6G7h8I9j0K1l2'])
	})

	// Purpose：「去中文」要清掉中文与全角标点但保留 ASCII。
	// Scenario：中英混排文本。
	// Acceptance：中文与全角冒号被移除，英文、数字与 URL 结构保留。
	it('去掉中文与全角标点并保留 ASCII', () => {
		expect(stripChinese('密钥：sk-abc12345，网址：https://a.com/v1')).toBe(
			'sk-abc12345https://a.com/v1',
		)
	})
})
