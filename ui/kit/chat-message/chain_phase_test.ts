import { describe, expect, it } from 'vitest'
import type { ChatMessage, ChatReasoningPart, ChatToolPart } from './types.js'
import { chainCountsOf, chainPhaseOf, isAwaitingModel, isChainPartActive } from './chain_phase.js'

const BASE: ChatMessage = {
	id: 'm1',
	role: 'assistant',
	text: '',
	parts: [],
	status: 'streaming',
}

function reasoning(id: string, attemptId?: number): ChatReasoningPart {
	return attemptId === undefined
		? { id, type: 'reasoning', text: '思考' }
		: { id, type: 'reasoning', text: '思考', attemptId }
}

function tool(id: string, status: ChatToolPart['tool']['status']): ChatToolPart {
	return {
		id,
		type: 'tool',
		tool: { id, name: 'bash', kind: 'execute', title: 'bash ls', status, input: '{"command":"ls"}' },
	}
}

function message(parts: ChatMessage['parts'], status: ChatMessage['status'] = 'streaming'): ChatMessage {
	return { ...BASE, parts, status }
}

describe('点阵阶段映射', () => {
	it('新消息还没有内容时等待模型（searching）', () => {
		const m = message([])
		expect(chainPhaseOf(m)).toBe('searching')
		expect(isAwaitingModel(m)).toBe(true)
	})

	it('当前尝试的思考内容 → thinking', () => {
		const m = message([reasoning('r1', 1)])
		expect(chainPhaseOf(m)).toBe('thinking')
		expect(isAwaitingModel(m)).toBe(false)
	})

	it('新尝试提交旧思考后回到等待下一次输出（searching）', () => {
		const m = message([reasoning('r1')])
		expect(chainPhaseOf(m)).toBe('searching')
		expect(isAwaitingModel(m)).toBe(true)
	})

	it('工具运行中 → coding；工具结束后等待下一次输出 → searching', () => {
		const running = message([tool('t1', 'running')])
		expect(chainPhaseOf(running)).toBe('coding')
		expect(isAwaitingModel(running)).toBe(false)

		const done = message([tool('t1', 'completed')])
		expect(chainPhaseOf(done)).toBe('searching')
		expect(isAwaitingModel(done)).toBe(true)
	})

	it('当前尝试的正文 → writing；提交后再等待新输出 → searching', () => {
		const streaming = message([{ id: 'x1', type: 'text', text: '好的', attemptId: 1 }])
		expect(chainPhaseOf(streaming)).toBe('writing')
		expect(isAwaitingModel(streaming)).toBe(false)

		const committed = message([{ id: 'x1', type: 'text', text: '好的' }])
		expect(chainPhaseOf(committed)).toBe('searching')
		expect(isAwaitingModel(committed)).toBe(true)
	})

	it('回合结束后不再处于任何运行阶段', () => {
		const m = message([reasoning('r1')], 'done')
		expect(chainPhaseOf(m)).toBe('writing')
		expect(isAwaitingModel(m)).toBe(false)
	})

	it('摘要条目只在最新且属于当前尝试时活跃', () => {
		const active = reasoning('r1', 1)
		expect(isChainPartActive(message([active]), active)).toBe(true)

		// 已提交的思考不再活跃
		const committed = reasoning('r1')
		expect(isChainPartActive(message([committed]), committed)).toBe(false)

		// 不是最新的片段不活跃
		const older = reasoning('r0')
		expect(isChainPartActive(message([older, reasoning('r1', 2)]), older)).toBe(false)

		// 工具运行中活跃，结束后不活跃
		const running = tool('t1', 'running')
		expect(isChainPartActive(message([running]), running)).toBe(true)
		const done = tool('t1', 'completed')
		expect(isChainPartActive(message([done]), done)).toBe(false)

		// 非 streaming 一律不活跃
		expect(isChainPartActive(message([active], 'done'), active)).toBe(false)
	})
})

describe('头部统计', () => {
	it('只计思考与工具；失败的工具单独累计', () => {
		const m = message([
			reasoning('r1'),
			reasoning('r2'),
			tool('t1', 'completed'),
			tool('t2', 'failed'),
			tool('t3', 'failed'),
			tool('t4', 'running'),
			{ id: 'x1', type: 'text', text: '正文', attemptId: 1 },
		], 'done')

		expect(chainCountsOf(m)).toEqual({ reasoning: 2, tools: 4, failedTools: 2 })
	})

	it('空消息与无失败工具的消息计数为零', () => {
		expect(chainCountsOf(message([], 'done'))).toEqual({ reasoning: 0, tools: 0, failedTools: 0 })
		expect(chainCountsOf(message([tool('t1', 'completed')], 'done'))).toEqual({
			reasoning: 0,
			tools: 1,
			failedTools: 0,
		})
	})
})
