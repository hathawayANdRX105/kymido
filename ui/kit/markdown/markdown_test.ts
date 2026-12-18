import { describe, expect, it } from 'vitest'
import { render } from 'svelte/server'
import { Markdown } from './index.js'

describe('Markdown 渲染组件', () => {
	it('移除原始 HTML 而不创建脚本或事件处理器', () => {
		const body = render(Markdown, {
			props: {
				source: '<script>alert(1)</script>\n\n<img src="x" onerror="alert(1)">',
			},
		}).body

		expect(body).not.toMatch(/<script\b|<img\b|onerror=/i)
	})

	it.each([
		'[危险链接](javascript:alert%281%29)',
		'[危险链接](JaVaScRiPt:alert%281%29)',
		'[危险链接](javascript&#58;alert%281%29)',
		'![危险图片](data:text/html;base64,PHNjcmlwdD4=)',
	])('移除不安全协议而保留可读标签：%s', (source) => {
		const body = render(Markdown, { props: { source } }).body

		expect(body).not.toMatch(/(?:href|src)\s*=/i)
		expect(body).toContain('危险')
	})
})
