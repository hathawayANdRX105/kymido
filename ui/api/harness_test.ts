import { afterEach, describe, expect, it, vi } from 'vitest'
import { HarnessTransport, type ChatStreamEvent } from './harness.js'

const originalFetch = globalThis.fetch

afterEach(() => {
	globalThis.fetch = originalFetch
	vi.restoreAllMocks()
})

describe('HarnessTransport 流生命周期', () => {
	it('收到 done 帧后等待响应 EOF，不取消服务端流', async () => {
		let controller!: ReadableStreamDefaultController<Uint8Array>
		const cancelled = vi.fn()
		const body = new ReadableStream<Uint8Array>({
			start(streamController) {
				controller = streamController
			},
			cancel: cancelled,
		})
		globalThis.fetch = vi.fn(async () => new Response(body))

		const transport = new HarnessTransport('session-1', '/tmp')
		const events: ChatStreamEvent[] = []
		const sending = transport.send('prompt', new AbortController().signal, (event) =>
			events.push(event),
		)
		controller.enqueue(
			new TextEncoder().encode(
				'{"type":"text","text":"answer","attempt_id":1}\n{"type":"done","stop_reason":"end_turn"}\n',
			),
		)
		controller.close()

		await expect(sending).resolves.toBe('end_turn')
		expect(events).toEqual([{ type: 'text', text: 'answer', attempt_id: 1 }])
		expect(cancelled).not.toHaveBeenCalled()
	})

	it('持续读取流事件直到 done 与 EOF 到达', async () => {
		let controller!: ReadableStreamDefaultController<Uint8Array>
		const body = new ReadableStream<Uint8Array>({
			start(streamController) {
				controller = streamController
			},
		})
		globalThis.fetch = vi.fn(async () => new Response(body))

		const transport = new HarnessTransport('session-2', '/tmp')
		const events: ChatStreamEvent[] = []
		const sending = transport.send('prompt', new AbortController().signal, (event) =>
			events.push(event),
		)
		controller.enqueue(
			new TextEncoder().encode('{"type":"reasoning","text":"thinking","attempt_id":2}\n'),
		)
		await Promise.resolve()
		controller.enqueue(new TextEncoder().encode('{"type":"done","stop_reason":"failed"}\n'))
		controller.close()

		await expect(sending).resolves.toBe('failed')
		expect(events).toEqual([{ type: 'reasoning', text: 'thinking', attempt_id: 2 }])
	})

	it('拼接跨 chunk 分片的 NDJSON 行', async () => {
		let controller!: ReadableStreamDefaultController<Uint8Array>
		const body = new ReadableStream<Uint8Array>({
			start(streamController) {
				controller = streamController
			},
		})
		globalThis.fetch = vi.fn(async () => new Response(body))

		const transport = new HarnessTransport('session-split', '/tmp')
		const events: ChatStreamEvent[] = []
		const sending = transport.send('prompt', new AbortController().signal, (event) =>
			events.push(event),
		)
		const encoder = new TextEncoder()
		const line = encoder.encode('{"type":"text","text":"split","attempt_id":4}\n')
		controller.enqueue(line.slice(0, 12))
		await Promise.resolve()
		controller.enqueue(line.slice(12))
		controller.enqueue(encoder.encode('{"type":"done","stop_reason":"end_turn"}\n'))
		controller.close()

		await expect(sending).resolves.toBe('end_turn')
		expect(events).toEqual([{ type: 'text', text: 'split', attempt_id: 4 }])
	})

	it('先建会话再发送 prompt', async () => {
		const bodies: unknown[] = []
		const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
			bodies.push(init?.body)
			if (String(input) === '/api/harness/session')
				return jsonResponse({ session_id: 'new-session', cwd: '/work' })
			return new Response('{"type":"done","stop_reason":"end_turn"}\n')
		})
		globalThis.fetch = fetchMock

		const transport = new HarnessTransport()
		await expect(transport.send('hi', new AbortController().signal, () => {})).resolves.toBe(
			'end_turn',
		)
		expect(fetchMock.mock.calls.map(([url]) => String(url))).toEqual([
			'/api/harness/session',
			'/api/harness/prompt',
		])
		expect(JSON.parse(String(bodies[1]))).toMatchObject({
			session_id: 'new-session',
			text: 'hi',
		})
	})

	it('非 2xx 抛带服务端 message 的错误', async () => {
		globalThis.fetch = vi.fn(async () => jsonResponse({ message: 'prompt rejected' }, 500))
		const transport = new HarnessTransport('session-error', '/tmp')
		await expect(
			transport.send('prompt', new AbortController().signal, () => {}),
		).rejects.toThrow('prompt rejected')
	})

	it('cancel 向 /api/harness/cancel 发送 POST', async () => {
		const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
			new Response(null, { status: 204 }),
		)
		globalThis.fetch = fetchMock
		const transport = new HarnessTransport('session-9', '/tmp')

		await transport.cancel()

		expect(fetchMock).toHaveBeenCalledOnce()
		const [path, init] = fetchMock.mock.calls[0]!
		expect(path).toBe('/api/harness/cancel')
		expect(init?.method).toBe('POST')
		expect(JSON.parse(String(init?.body))).toEqual({ session_id: 'session-9' })
	})

	it('中止的流返回 cancelled', async () => {
		const controller = new AbortController()
		const body = new ReadableStream<Uint8Array>({
			start(streamController) {
				streamController.error(new Error('aborted'))
			},
		})
		globalThis.fetch = vi.fn(async () => new Response(body))
		const transport = new HarnessTransport('session-abort', '/tmp')
		controller.abort()

		await expect(transport.send('prompt', controller.signal, () => {})).resolves.toBe(
			'cancelled',
		)
	})
})

function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' },
	})
}
