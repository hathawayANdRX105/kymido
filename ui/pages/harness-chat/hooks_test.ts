import { describe, expect, it, vi } from 'vitest'
import type { ChatStreamEvent, ChatTransport, HarnessHistoryMessage } from '$api'
import { t } from '$i18n/index.svelte.js'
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

describe('HarnessChatStore 分支元数据', () => {
	it('syncMetadata 补齐已有用户消息的 seq、parentSeq 与版本', async () => {
		let history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: 'hello' },
			{ seq: 2, kind: 'final', text: 'world' },
			{ seq: 3, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		const transport: ChatTransport = {
			async send(_input, _signal, onEvent) {
				onEvent({ type: 'final', text: 'again', attempt_id: 1 })
				return 'end_turn'
			},
		}
		const store = new HarnessChatStore(
			() => transport,
			async () => history,
		)
		await store.load('session-meta')
		expect(store.messages).toHaveLength(2)
		expect(store.messages[0]?.seq).toBe(1)
		expect(store.messages[0]?.version).toBeUndefined()

		history = [
			...history,
			{
				seq: 4,
				kind: 'input',
				text: 'hello again',
				parentSeq: 2,
				version: { index: 1, count: 2, prevSeq: 1, nextSeq: null },
			},
			{ seq: 5, kind: 'final', text: 'again' },
			{ seq: 6, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		await store.send('hello again', 'session-meta', '/tmp')
		expect(store.messages).toHaveLength(4)
		expect(store.messages[2]).toMatchObject({ role: 'user', text: 'hello again' })
		expect(store.messages[2]?.seq).toBeUndefined()

		const firstUser = store.messages[0]
		const firstAssistant = store.messages[1]
		await store.syncMetadata('session-meta')
		expect(store.messages).toHaveLength(4)
		// 已对齐的用户消息保持对象身份，只替换元数据发生变化的用户消息。
		expect(store.messages[0]).toBe(firstUser)
		expect(store.messages[1]).toBe(firstAssistant)
		expect(store.messages[0]).toMatchObject({ role: 'user', seq: 1, parentSeq: null })
		expect(store.messages[0]?.version).toBeUndefined()
		expect(store.messages[2]).toMatchObject({
			role: 'user',
			seq: 4,
			parentSeq: 2,
			version: { index: 1, count: 2, prevSeq: 1, nextSeq: null },
		})

		const syncedFirstUser = store.messages[0]
		const syncedSecondUser = store.messages[2]
		await store.syncMetadata('session-meta')
		expect(store.messages[0]).toBe(syncedFirstUser)
		expect(store.messages[2]).toBe(syncedSecondUser)
	})
})

describe('HarnessChatStore 编辑分支', () => {
	it('truncateFrom 丢弃目标消息及后续消息，重新发送不进入 loading', async () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: 'first' },
			{ seq: 2, kind: 'final', text: 'answer 1' },
			{ seq: 3, kind: 'turn_end', text: '', stopReason: 'end_turn' },
			{ seq: 4, kind: 'input', text: 'second', parentSeq: 3 },
			{ seq: 5, kind: 'final', text: 'answer 2' },
			{ seq: 6, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		const transport: ChatTransport = {
			async send(_input, _signal, onEvent) {
				onEvent({ type: 'response_start', attempt_id: 1 })
				onEvent({ type: 'final', text: 'answer 2 edited', attempt_id: 1 })
				return 'end_turn'
			},
		}
		const store = new HarnessChatStore(
			() => transport,
			async () => history,
		)
		await store.load('session-edit')
		expect(store.messages).toHaveLength(4)
		const firstUser = store.messages[0]
		const firstAssistant = store.messages[1]

		expect(store.truncateFrom('session-edit', store.messages[2].id)).toBe(true)
		expect(store.messages).toHaveLength(2)
		expect(store.messages[0]).toBe(firstUser)
		expect(store.messages[1]).toBe(firstAssistant)
		expect(store.loading).toBe(false)

		await store.send('second edited', 'session-edit', '/tmp')
		expect(store.loading).toBe(false)
		expect(store.messages.map((message) => message.text)).toEqual([
			'first',
			'answer 1',
			'second edited',
			'answer 2 edited',
		])
	})
})

describe('HarnessChatStore 分支缓存', () => {
	it('首次切换分支加载历史并登记缓存，再次切回直接复用快照', async () => {
		const branchA: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: 'first' },
			{ seq: 2, kind: 'final', text: 'answer a' },
			{ seq: 3, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		const branchB: HarnessHistoryMessage[] = [
			{
				seq: 4,
				kind: 'input',
				text: 'first edited',
				parentSeq: null,
				version: { index: 1, count: 2, prevSeq: 1, nextSeq: null },
			},
			{ seq: 5, kind: 'final', text: 'answer b' },
			{ seq: 6, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		let current = branchA
		const fetchHistory = vi.fn(async () => current)
		const store = new HarnessChatStore(
			() => ({
				async send() {
					return 'end_turn'
				},
			}),
			fetchHistory,
		)
		await store.load('session-branch')
		expect(fetchHistory).toHaveBeenCalledTimes(1)
		expect(store.branchSnapshot('session-branch', 1)).not.toBeNull()
		const snapshotA = store.messages

		// 初始加载已按最后一条用户消息 seq 登记缓存，直接切到同一分支不再请求历史。
		current = branchA
		await store.showBranch('session-branch', 1)
		expect(fetchHistory).toHaveBeenCalledTimes(1)
		expect(store.messages[0]).toBe(snapshotA[0])

		// 未缓存的分支首次加载后按目标 seq 登记缓存。
		current = branchB
		await store.showBranch('session-branch', 4)
		expect(fetchHistory).toHaveBeenCalledTimes(2)
		expect(store.messages.map((message) => message.text)).toEqual(['first edited', 'answer b'])
		const snapshotB = store.messages
		expect(store.branchSnapshot('session-branch', 4)?.[0]).toBe(snapshotB[0])

		// 再切回旧分支：命中缓存，不再拉取历史。
		current = branchA
		await store.showBranch('session-branch', 1)
		expect(fetchHistory).toHaveBeenCalledTimes(2)
		expect(store.messages[0]).toBe(snapshotA[0])
	})

	it('refresh 按 checkout 目标 seq 登记缓存；truncateFrom、send 与 reset 清空缓存', async () => {
		const history: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: 'first' },
			{ seq: 2, kind: 'final', text: 'answer 1' },
			{ seq: 3, kind: 'turn_end', text: '', stopReason: 'end_turn' },
			{ seq: 4, kind: 'input', text: 'second', parentSeq: 3 },
			{ seq: 5, kind: 'final', text: 'answer 2' },
			{ seq: 6, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		const fetchHistory = vi.fn(async () => history)
		const transport: ChatTransport = {
			async send(_input, _signal, onEvent) {
				onEvent({ type: 'final', text: 'continued', attempt_id: 1 })
				return 'end_turn'
			},
		}
		const store = new HarnessChatStore(() => transport, fetchHistory)
		await store.load('session-cache')
		expect(store.branchSnapshot('session-cache', 4)).not.toBeNull()

		await store.refresh('session-cache', 1)
		expect(store.branchSnapshot('session-cache', 1)).not.toBeNull()
		const calls = fetchHistory.mock.calls.length
		await store.showBranch('session-cache', 1)
		expect(fetchHistory).toHaveBeenCalledTimes(calls)

		store.truncateFrom('session-cache', store.messages[2].id)
		expect(store.branchSnapshot('session-cache', 1)).toBeNull()
		expect(store.branchSnapshot('session-cache', 4)).toBeNull()

		await store.refresh('session-cache', 1)
		expect(store.branchSnapshot('session-cache', 1)).not.toBeNull()
		await store.send('next', 'session-cache', '/tmp')
		expect(store.branchSnapshot('session-cache', 1)).toBeNull()

		await store.refresh('session-cache', 1)
		expect(store.branchSnapshot('session-cache', 1)).not.toBeNull()
		store.reset()
		expect(store.branchSnapshot('session-cache', 1)).toBeNull()
	})

	it('迟到的 syncMetadata 响应不会覆盖已切换分支的元数据', async () => {
		const branchA: HarnessHistoryMessage[] = [
			{ seq: 1, kind: 'input', text: 'first' },
			{ seq: 2, kind: 'final', text: 'answer a' },
			{ seq: 3, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		const branchB: HarnessHistoryMessage[] = [
			{
				seq: 4,
				kind: 'input',
				text: 'first edited',
				parentSeq: null,
				version: { index: 1, count: 2, prevSeq: 1, nextSeq: null },
			},
			{ seq: 5, kind: 'final', text: 'answer b' },
			{ seq: 6, kind: 'turn_end', text: '', stopReason: 'end_turn' },
		]
		let current = branchA
		const pending = defer<HarnessHistoryMessage[]>()
		let holdNext = false
		const fetchHistory = vi.fn(async () => {
			if (holdNext) {
				holdNext = false
				return pending.promise
			}
			return current
		})
		const store = new HarnessChatStore(
			() => ({
				async send() {
					return 'end_turn'
				},
			}),
			fetchHistory,
		)
		await store.load('session-meta-race')

		holdNext = true
		const syncing = store.syncMetadata('session-meta-race')
		current = branchB
		await store.refresh('session-meta-race', 4)
		expect(store.messages[0]).toMatchObject({ text: 'first edited', seq: 4 })

		pending.resolve(branchA)
		await syncing
		expect(store.messages[0]).toMatchObject({
			text: 'first edited',
			seq: 4,
			version: { index: 1, count: 2, prevSeq: 1, nextSeq: null },
		})
	})
})

describe('HarnessChatStore 并发加载', () => {
	it('正在加载时再次 load 等待同一次历史请求', async () => {
		const gate = defer<HarnessHistoryMessage[]>()
		let calls = 0
		const transport: ChatTransport = {
			async send() {
				return 'end_turn'
			},
		}
		const store = new HarnessChatStore(
			() => transport,
			() => {
				calls += 1
				return gate.promise
			},
		)

		const first = store.load('session-concurrent')
		const second = store.load('session-concurrent')
		expect(calls).toBe(1)
		expect(store.loading).toBe(true)

		gate.resolve([{ seq: 1, kind: 'input', text: 'hello' }])
		await Promise.all([first, second])
		expect(store.loading).toBe(false)
		expect(store.messages.map((message) => message.text)).toEqual(['hello'])
	})
})

describe('HarnessChatStore 加载与发送竞态', () => {
	it('历史加载未完成时发送不会停留在加载骨架', async () => {
		const historyGate = defer<HarnessHistoryMessage[]>()
		const transport: ChatTransport = {
			async send(_input, _signal, onEvent) {
				onEvent({ type: 'error', message: 'Failed' })
				return 'failed'
			},
		}
		const store = new HarnessChatStore(
			() => transport,
			() => historyGate.promise,
		)

		const loading = store.load('session-race')
		expect(store.loading).toBe(true)

		const sending = store.send('你好', 'session-race', '/tmp')
		expect(store.loading).toBe(false)

		// 迟到的历史结果因序号过期被丢弃，不覆盖刚发出的消息。
		historyGate.resolve([{ seq: 1, kind: 'input', text: 'stale' }])
		await Promise.all([loading, sending])

		expect(store.loading).toBe(false)
		expect(store.messages.map((message) => message.text)).toEqual(['你好', ''])
		expect(store.messages.at(-1)?.status).toBe('error')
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

describe('HarnessChatStore 错误文案', () => {
	it('失败时优先显示 error 事件里的具体原因，没有时用通用文案', async () => {
		const withDetail: ChatTransport = {
			async send(_input, _signal, onEvent) {
				onEvent({ type: 'error', message: 'Failed: upstream HTTP 400: unsupported reasoning_effort' })
				return 'failed'
			},
		}
		const store = new HarnessChatStore(
			() => withDetail,
			async () => [],
		)
		await store.send('你好', 'session-error-detail', '/tmp')
		expect(store.messages.at(-1)?.error).toBe('Failed: upstream HTTP 400: unsupported reasoning_effort')

		const withoutDetail: ChatTransport = {
			async send() {
				return 'failed'
			},
		}
		const plain = new HarnessChatStore(
			() => withoutDetail,
			async () => [],
		)
		await plain.send('你好', 'session-error-plain', '/tmp')
		expect(plain.messages.at(-1)?.error).toBe(t('chat.turn_failed'))
	})
})
