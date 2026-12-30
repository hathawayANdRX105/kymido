import { describe, expect, it } from 'vitest'
import { render } from 'svelte/server'
import AssistantMessage from './assistant_message.svelte'
import type { ChatMessage } from './types.js'

function assistant(over: Partial<ChatMessage> = {}): ChatMessage {
	return {
		id: 'a1',
		role: 'assistant',
		text: '',
		parts: [],
		status: 'done',
		...over,
	}
}

describe('助手消息工作记录头部', () => {
	it('只有过程正文、无统计无耗时时头部仍有名称，触发器可展开', () => {
		const message = assistant({
			text: '过程正文',
			parts: [{ id: 'p1', type: 'text', text: '过程正文', seq: 2 }],
			status: 'final_missing',
		})
		const { body } = render(AssistantMessage, { props: { message } })
		// 头部触发器必须有可见名称，否则高度为 0 且无名称，面板点不开。
		const trigger = body.slice(body.indexOf('data-slot="collapsible-trigger"'))
		expect(trigger).toContain('工作记录')
		expect(trigger).toContain('aria-expanded="false"')
	})

	it('统计与耗时在最终回复下方，不在头部行', () => {
		const message = assistant({
			text: '过程正文',
			parts: [
				{ id: 'p1', type: 'reasoning', text: '想一下', seq: 2 },
				{ id: 'p2', type: 'final', text: '已修好。' },
			],
			elapsedMs: 38_000,
		})
		const { body } = render(AssistantMessage, { props: { message } })
		const triggerEnd = body.indexOf('</button>')
		const statsAt = body.indexOf('data-chain-stats')
		expect(statsAt).toBeGreaterThan(triggerEnd)
		expect(body.slice(statsAt)).toContain('38s')
	})
})
