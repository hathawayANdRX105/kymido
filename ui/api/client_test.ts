import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
	api,
	clearSession,
	errorMessage,
	onSessionCleared,
	readAccessToken,
	storeSessionTokens,
} from './client.js'
import { getActiveApiRequestCount } from './activity.js'
import { MemoryWindow } from '../../tests/browser-storage.js'

const originalFetch = globalThis.fetch

beforeEach(() => {
	vi.stubGlobal('window', new MemoryWindow())
	clearSession()
})

afterEach(() => {
	clearSession()
	globalThis.fetch = originalFetch
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' },
	})
}

describe('请求方法与凭据', () => {
	it('注入已存 Bearer，并发送方法对应的请求体', async () => {
		storeSessionTokens('fake-access', '', 'local')
		const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ ok: true }))
		globalThis.fetch = fetchMock

		expect(await api.post('/api/thing', { name: 'x' })).toEqual({ ok: true })

		const [path, init] = fetchMock.mock.calls[0]!
		expect(path).toBe('/api/thing')
		expect(init?.method).toBe('POST')
		expect(JSON.parse(String(init?.body))).toEqual({ name: 'x' })
		expect(new Headers(init?.headers).get('authorization')).toBe('Bearer fake-access')
		expect(new Headers(init?.headers).get('content-type')).toBe('application/json')
	})

	it('没有令牌时不发送 authorization 头', async () => {
		const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ ok: true }))
		globalThis.fetch = fetchMock
		await api.get('/api/thing')
		expect(new Headers(fetchMock.mock.calls[0]![1]?.headers).get('authorization')).toBeNull()
	})

	it('空的 refresh 令牌不会被持久化', () => {
		storeSessionTokens('fake-access', '', 'session')
		expect(readAccessToken()).toBe('fake-access')
		expect(window.sessionStorage.getItem('ferrite_refresh_token')).toBeNull()
	})
})

describe('错误分类', () => {
	it('fetch 失败归类为传输错误', async () => {
		globalThis.fetch = vi.fn().mockRejectedValueOnce(new TypeError('Test network unavailable'))
		await expect(api.get('/api/thing')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'transport',
			status: undefined,
			message: 'Test network unavailable',
		})
	})

	it.each([
		{
			label: 'JSON message',
			status: 409,
			contentType: 'application/json',
			body: JSON.stringify({ code: 'CONFLICT', message: 'Name already exists' }),
			message: 'Name already exists',
		},
		{
			label: 'JSON code fallback',
			status: 400,
			contentType: 'application/json',
			body: JSON.stringify({ code: 'BAD_REQUEST' }),
			message: 'BAD_REQUEST',
		},
		{
			label: 'text422',
			status: 422,
			contentType: 'text/plain',
			body: '  Display name is required.  ',
			message: 'Display name is required.',
		},
		{
			label: 'HTML503',
			status: 503,
			contentType: 'text/html',
			body: '<!doctype html><html><script>untrusted()</script><body>Unavailable</body></html>',
			message: 'HTTP 503',
		},
		{ label: 'empty500', status: 500, contentType: 'text/plain', body: '', message: 'HTTP 500' },
	])('对 $label 保留 HTTP kind/status', async ({ status, contentType, body, message }) => {
		globalThis.fetch = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				new Response(body, { status, headers: { 'content-type': contentType } }),
			)

		await expect(api.get('/api/thing')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'http',
			status,
			message,
		})
	})

	it('限制纯文本 HTTP 错误消息的长度', async () => {
		globalThis.fetch = vi.fn().mockResolvedValueOnce(new Response('x'.repeat(800), { status: 422 }))
		await expect(api.get('/api/thing')).rejects.toMatchObject({
			kind: 'http',
			status: 422,
			message: 'x'.repeat(500),
		})
	})

	it('读取错误体失败时保留 HTTP 状态', async () => {
		const response = new Response('unreadable', { status: 503 })
		vi.spyOn(response, 'text').mockRejectedValueOnce(new Error('test response stream failed'))
		globalThis.fetch = vi.fn<typeof fetch>().mockResolvedValueOnce(response)

		await expect(api.get('/api/thing')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'http',
			status: 503,
			message: 'HTTP 503',
		})
	})

	it('严格拒绝畸形的成功 JSON', async () => {
		globalThis.fetch = vi.fn<typeof fetch>().mockResolvedValueOnce(
			new Response('{malformed', {
				status: 200,
				headers: { 'content-type': 'application/json' },
			}),
		)
		await expect(api.get('/api/thing')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'decode',
			status: undefined,
		})
	})

	it('401 抛出 unauthorized 并清除会话', async () => {
		storeSessionTokens('fake-access', 'fake-refresh', 'session')
		const listener = vi.fn()
		const stop = onSessionCleared(listener)
		try {
			globalThis.fetch = vi
				.fn<typeof fetch>()
				.mockResolvedValueOnce(new Response('expired', { status: 401 }))

			await expect(api.get('/api/thing')).rejects.toMatchObject({
				name: 'ApiError',
				kind: 'unauthorized',
				status: 401,
			})
			expect(readAccessToken()).toBeNull()
			expect(listener).toHaveBeenCalledExactlyOnceWith('expired')
		} finally {
			stop()
		}
	})
})

describe('请求活动计数', () => {
	it('成功与失败后都归零', async () => {
		globalThis.fetch = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(jsonResponse({ ok: true }))
			.mockRejectedValueOnce(new Error('down'))

		await api.get('/api/ok')
		expect(getActiveApiRequestCount()).toBe(0)
		await expect(api.get('/api/fail')).rejects.toMatchObject({ kind: 'transport' })
		expect(getActiveApiRequestCount()).toBe(0)
	})
})

describe('errorMessage', () => {
	it('优先使用 ApiError 的消息，否则退回错误或字符串', () => {
		expect(errorMessage(new Error('plain'))).toBe('plain')
		expect(errorMessage('raw')).toBe('raw')
	})
})
