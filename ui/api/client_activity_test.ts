import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { api, clearSession } from './client.js'
import { getActiveApiRequestCount, getApiRequestSequence, waitForApiIdle } from './activity.js'
import { deferred, jsonResponse } from '../../tests/browser-storage.js'

let fetchMock: Mock<typeof fetch>

beforeEach(() => {
	clearSession()
	vi.useFakeTimers()
	fetchMock = vi.fn<typeof fetch>()
	vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
	clearSession()
	vi.useRealTimers()
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

describe('API activity during navigation', () => {
	it('does not wait for an active request predating the snapshot', async () => {
		const pending = deferred<Response>()
		fetchMock.mockReturnValueOnce(pending.promise)
		const request = api.get('/api/pre-snapshot')
		const idle = waitForApiIdle(getApiRequestSequence(), 20)
		try {
			await vi.advanceTimersByTimeAsync(20)
			await idle
			expect(getActiveApiRequestCount()).toBe(1)
		} finally {
			pending.resolve(jsonResponse({ ok: true }))
			await request
		}
	})

	it('waits for post-snapshot requests and a full quiet period', async () => {
		const snapshot = getApiRequestSequence()
		const pending = deferred<Response>()
		fetchMock.mockReturnValueOnce(pending.promise)
		const request = api.get('/api/destination')
		let resolved = false
		const idle = waitForApiIdle(snapshot, 20).then(() => {
			resolved = true
		})
		await vi.advanceTimersByTimeAsync(100)
		expect(resolved).toBe(false)
		pending.resolve(jsonResponse({ ok: true }))
		await request
		await vi.advanceTimersByTimeAsync(19)
		expect(resolved).toBe(false)
		await vi.advanceTimersByTimeAsync(1)
		await idle
		expect(resolved).toBe(true)
	})

	it('restarts the quiet period when another request begins', async () => {
		let resolved = false
		const idle = waitForApiIdle(getApiRequestSequence(), 50).then(() => {
			resolved = true
		})
		await vi.advanceTimersByTimeAsync(40)
		const pending = deferred<Response>()
		fetchMock.mockReturnValueOnce(pending.promise)
		const request = api.get('/api/follow-up')
		await vi.advanceTimersByTimeAsync(20)
		expect(resolved).toBe(false)
		pending.resolve(jsonResponse({ ok: true }))
		await request
		await vi.advanceTimersByTimeAsync(49)
		expect(resolved).toBe(false)
		await vi.advanceTimersByTimeAsync(1)
		await idle
		expect(resolved).toBe(true)
	})

	it('releases request activity after a transport rejection', async () => {
		fetchMock.mockRejectedValueOnce(new Error('Network unavailable'))
		await expect(api.get('/api/failure')).rejects.toMatchObject({ kind: 'transport' })
		expect(getActiveApiRequestCount()).toBe(0)
		const idle = waitForApiIdle(0, 20)
		await vi.advanceTimersByTimeAsync(20)
		await idle
	})

	it('cancels an idle wait without cancelling its outstanding request', async () => {
		const snapshot = getApiRequestSequence()
		const pending = deferred<Response>()
		fetchMock.mockReturnValueOnce(pending.promise)
		const request = api.get('/api/pending')
		const controller = new AbortController()
		const outcome = expect(waitForApiIdle(snapshot, 20, controller.signal)).rejects.toMatchObject({
			name: 'AbortError',
		})
		controller.abort()
		await outcome
		expect(getActiveApiRequestCount()).toBe(1)
		pending.resolve(jsonResponse({ ok: true }))
		await expect(request).resolves.toEqual({ ok: true })
		expect(getActiveApiRequestCount()).toBe(0)
		expect(vi.getTimerCount()).toBe(0)
	})

	it('rejects an already-aborted idle wait without scheduling a timer', async () => {
		const controller = new AbortController()
		controller.abort()
		await expect(
			waitForApiIdle(getApiRequestSequence(), 20, controller.signal),
		).rejects.toMatchObject({ name: 'AbortError' })
		expect(vi.getTimerCount()).toBe(0)
	})
})
