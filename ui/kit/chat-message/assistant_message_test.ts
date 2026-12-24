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
	it('只有过程正文、无统计无耗时时回退显示工作记录标签（触发器有名称、可展开）', () => {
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

	it('有统计项时头部显示统计，不再重复工作记录标签', () => {
		const message = assistant({
			text: '过程正文',
			parts: [
				{ id: 'p1', type: 'reasoning', text: '想一下', seq: 2 },
				{ id: 'p2', type: 'text', text: '过程正文', seq: 3 },
			],
		})
		const { body } = render(AssistantMessage, { props: { message } })
		expect(body).toContain('data-chain-stats')
		expect(body).not.toContain('工作记录')
	})
})
