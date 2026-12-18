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
})
