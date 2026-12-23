import { describe, expect, it } from 'vitest'
import { render } from 'svelte/server'
import ErrorStep from './error_step.svelte'

describe('错误面板', () => {
	it('显示 error 标签、圆点与首行摘要，详情默认收起', () => {
		const error = 'Failed: upstream HTTP 413: {"error":{"message":"Request too large"}}'
		const { body } = render(ErrorStep, { props: { error } })
		expect(body).toContain('>error<')
		expect(body).toContain('•')
		expect(body).toContain('upstream HTTP 413')
		expect(body).not.toContain('Failed')
		expect(body).toContain('data-chat-error')
		expect(body).not.toContain('<pre')
	})

	it('多行错误只用首行做摘要，完整文本放在标题里', () => {
		const error = 'Failed: first line\nsecond line'
		const { body } = render(ErrorStep, { props: { error } })
		expect(body).toContain('title="first line\nsecond line"')
		expect(body).toContain('first line')
	})

	it('没有详情时只显示 error 标签', () => {
		const { body } = render(ErrorStep, { props: { error: 'Failed' } })
		expect(body).toContain('>error<')
		expect(body).not.toContain('•')
	})
})
