import { describe, expect, it, vi } from 'vitest'
import type { ChatStreamEvent, ChatTransport, HarnessHistoryMessage } from '$api'
import { HarnessChatStore } from './hooks.svelte.js'
import { messagesFromHistory } from './view_model.js'

function defer<T>() {
	let resolve!: (value: T) => void
	let reject!: (reason?: unknown) => void
	const promise = new Promise<T>((res, rej) => {
		resolve = res
		reject = rej
	})
	return { promise, resolve, reject }
}

describe('历史消息有序 parts 重建', () => {
	it('逐条保留用户、思考、工具结果和最终助手正文的顺序', () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: 'check Cargo.toml' },
			{ seq: 2, kind: 'reasoning', text: 'Need to read file.' },
			{
				seq: 3,
				kind: 'tool_call',
				text: '',
				toolCallId: 'call_1',
				toolName: 'read',
				toolKind: 'read',
				toolInput: '{"path":"Cargo.toml"}',
			},
			{
				seq: 4,
				kind: 'tool_result',
				text: '',
				toolCallId: 'call_1',
				toolOutput: '[package]\\nname = "demo"',
				toolFailed: false,
			},
			{ seq: 5, kind: 'assistant', text: 'Done reading.' },
		]

		const messages = messagesFromHistory(history)
		expect(messages).toHaveLength(2)
		expect(messages[0]).toMatchObject({ role: 'user', text: 'check Cargo.toml', status: 'done' })
		expect(messages[1]?.parts.map((part) => part.type)).toEqual(['reasoning', 'tool', 'text'])
		expect(messages[1]?.parts[1]).toMatchObject({
			type: 'tool',
			tool: {
				id: 'call_1',
				status: 'completed',
				input: '{"path":"Cargo.toml"}',
				output: '[package]\\nname = "demo"',
			},
		})
		expect(messages[1]?.text).toBe('Done reading.')
	})

	it('标记失败工具并恢复无助手正文的尾部工具调用', () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: 'run test' },
			{
				seq: 2,
				kind: 'tool_call',
				text: '',
				toolCallId: 'call_2',
				toolName: 'bash',
				toolKind: 'execute',
				toolInput: '{"cmd":"false"}',
			},
			{
				seq: 3,
				kind: 'tool_result',
				text: '',
				toolCallId: 'call_2',
				toolOutput: 'exit 1',
				toolFailed: true,
			},
		]

		const messages = messagesFromHistory(history)
		expect(messages[1]?.parts).toEqual([
			expect.objectContaining({
				type: 'tool',
				tool: expect.objectContaining({ id: 'call_2', status: 'failed', output: 'exit 1' }),
			}),
		])
	})
})

describe('HarnessChatStore 后台隔离', () => {
	it('切换到 B 时 A 继续后台运行，切回 A 不丢工具', async () => {
		const gateA = defer<void>()
		let abortedA = false
		const cancelA = vi.fn(async () => {})
		let emitA!: (event: ChatStreamEvent) => void

		const transportA: ChatTransport = {
			async send(_input, signal, onEvent) {
				signal.addEventListener('abort', () => {
					abortedA = true
				})
				emitA = onEvent
				onEvent({ type: 'response_start', attempt_id: 1 })
				onEvent({ type: 'reasoning', text: 'thinking in A', attempt_id: 1 })
				onEvent({
					type: 'tool_start',
					id: 't1',
					name: 'read',
					kind: 'read',
					title: 'README.md',
				})
				await gateA.promise
				onEvent({
					type: 'tool_end',
					id: 't1',
					status: 'completed',
					output: 'hello',
				})
				onEvent({ type: 'response_start', attempt_id: 2 })
				onEvent({ type: 'final', text: 'answer from A', attempt_id: 2 })
				return 'end_turn'
			},
			cancel: cancelA,
		}

		const fetchHistory = vi.fn(async (id: string): Promise<HarnessHistoryMessage[]> => {
			if (id === 'sess-b') {
				return [{ seq: 1, kind: 'input', text: 'hello B' }]
			}
			return []
		})

		const store = new HarnessChatStore(() => transportA, fetchHistory)
		let stoppedReason: string | undefined
		const sendPromise = store.send('prompt A', 'sess-a', '/tmp', (reason) => {
			stoppedReason = reason
		})

		// A is actively running
		// A page unmount/remount clears only the visible view, not A's transport or run state.
		store.clearView()
		expect(abortedA).toBe(false)
		expect(cancelA).not.toHaveBeenCalled()
		expect(store.running).toBe(false)
		expect(store.messages).toEqual([])
		await store.load('sess-a')
		expect(store.running).toBe(true)
		expect(store.messages[1]?.parts[1]).toMatchObject({ type: 'tool', tool: { status: 'running' } })

		store.load('sess-a')

		expect(store.running).toBe(true)
		expect(store.messages).toHaveLength(2)
		expect(store.messages[1]?.parts).toHaveLength(2)

		// Switch to B while A is still running
		await store.load('sess-b')
		expect(abortedA).toBe(false)
		expect(cancelA).not.toHaveBeenCalled()
		expect(store.running).toBe(false)
		expect(store.messages.map((m) => m.text)).toEqual(['hello B'])

		// Emit additional delta on A while user is viewing B: B's visible messages stay untouched
		emitA({ type: 'text', text: 'streamed-', attempt_id: 1 })
		expect(store.messages.map((m) => m.text)).toEqual(['hello B'])

		// Complete A in background
		gateA.resolve()
		await sendPromise
		expect(stoppedReason).toBe('end_turn')

		// Switch back to A: restored from per-session state with tools and full text, no overwrite
		await store.load('sess-a')
		expect(store.running).toBe(false)
		expect(store.messages).toHaveLength(2)
		expect(store.messages[1]?.text).toBe('streamed-answer from A')
		expect(store.messages[1]?.parts[1]).toMatchObject({
			type: 'tool',
			tool: { status: 'completed', output: 'hello' },
		})
	})
})

describe('HarnessChatStore 最终报告契约', () => {
	it('取消回合后补载 Harness 持久化耗时', async () => {
		const gate = defer<void>()
		const transport: ChatTransport = {
			async send(_input, signal) {
				signal.addEventListener('abort', () => {})
				await gate.promise
				throw new DOMException('Aborted', 'AbortError')
			},
		}
		const store = new HarnessChatStore(
			() => transport,
			async () => [
				{ seq: 1, kind: 'turn_end', text: '', stopReason: 'cancelled', elapsedMs: 1_500 },
			],
		)

		const sending = store.send('prompt', 'session-cancel-elapsed', '/tmp')
		store.cancel('session-cancel-elapsed')
		gate.resolve()
		await sending
		await Promise.resolve()

		expect(store.messages.at(-1)).toMatchObject({
			status: 'stopped',
			elapsedMs: 1_500,
		})
	})

	it('发送结束后采用 Harness 历史中的回合耗时', async () => {
		const transport: ChatTransport = {
			async send(_input, _signal, onEvent) {
				onEvent({ type: 'response_start', attempt_id: 1 })
				onEvent({ type: 'final', text: '完成。', attempt_id: 1 })
				return 'end_turn'
			},
		}
		const store = new HarnessChatStore(
			() => transport,
			async () => [
				{ seq: 1, kind: 'input', text: 'prompt' },
				{ seq: 2, kind: 'final', text: '完成。' },
				{ seq: 3, kind: 'turn_end', text: '', stopReason: 'end_turn', elapsedMs: 4_200 },
			],
		)

		await store.send('prompt', 'session-elapsed', '/tmp')

		expect(store.messages.at(-1)).toMatchObject({
			status: 'done',
			elapsedMs: 4_200,
		})
	})

	it('end_turn 未携带非空最终报告时标记 final_missing', async () => {
		const transport: ChatTransport = {
			async send(_input, _signal, onEvent) {
				onEvent({ type: 'response_start', attempt_id: 1 })
				onEvent({ type: 'text', text: '过程内容', attempt_id: 1 })
				return 'end_turn'
			},
		}
		const store = new HarnessChatStore(
			() => transport,
			async () => [],
		)
		let stopReason = ''

		await store.send('prompt', 'session-final-missing', '/tmp', (reason) => {
			stopReason = reason
		})

		expect(stopReason).toBe('final_missing')
		expect(store.messages.at(-1)).toMatchObject({
			status: 'final_missing',
			text: '过程内容',
		})
	})
})

describe('HarnessChatStore 复位', () => {
	it('取消活动传输、清空可见消息并忽略迟到事件', async () => {
		const gate = defer<void>()
		let emit!: (event: ChatStreamEvent) => void
		let wasAborted = false
		const cancelled = vi.fn(async () => {})
		const completed = vi.fn()
		const transport: ChatTransport = {
			async send(_input, signal, onEvent) {
				signal.addEventListener('abort', () => {
					wasAborted = true
				})
				emit = onEvent
				await gate.promise
				onEvent({ type: 'text', text: 'late data', attempt_id: 1 })
				return 'cancelled'
			},
			cancel: cancelled,
		}
		const store = new HarnessChatStore(
			() => transport,
			async () => [],
		)
		const send = store.send('prompt', 'session-a', '/tmp', completed)
		expect(store.running).toBe(true)

		store.reset()
		expect(wasAborted).toBe(true)
		expect(cancelled).toHaveBeenCalledOnce()
		expect(store.running).toBe(false)
		expect(store.messages).toEqual([])
		emit({ type: 'text', text: 'ignored', attempt_id: 1 })
		gate.resolve()
		await send

		expect(store.messages).toEqual([])
		expect(completed).not.toHaveBeenCalled()
	})
})
