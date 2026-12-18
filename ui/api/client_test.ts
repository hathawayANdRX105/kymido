import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
	api,
	bindSessionRequests,
	clearSession,
	fetchSettings,
	invalidateSessionRequests,
	listSelfLogs,
	onSessionCleared,
	readAccessToken,
	readCredentialCheckpoint,
	readRefreshToken,
	readSessionCheckpoint,
	redeemCode,
	storeSessionTokens,
} from '$api'
import { deferred, MemoryStorage, MemoryWindow } from '../../tests/browser-storage.js'

const originalFetch = globalThis.fetch
let local: MemoryStorage
let tab: MemoryStorage

beforeEach(() => {
	const browser = new MemoryWindow()
	local = browser.localStorage
	tab = browser.sessionStorage
	vi.stubGlobal('window', browser)
	clearSession()
})

afterEach(() => {
	clearSession()
	globalThis.fetch = originalFetch
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

describe('受保护请求的刷新与会话栅栏', () => {
	// Purpose：准入拒绝必须与已开始响应的检查点校验区分开。
	// Scenario：已接受的会话暂停新的常规工作，而旧读取与绑定的资料检查点校验完成。
	// Acceptance：拒绝既不发起请求也不改检查点；旧响应与资料检查点仍有效，准入随后可恢复。
	it('只阻断新的常规准入而不作废已接受的响应检查点', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const credentialCheckpoint = readCredentialCheckpoint()
		const requestCheckpoint = readSessionCheckpoint()
		const reply = deferred<Response>()
		const fetchMock = vi
			.fn()
			.mockReturnValueOnce(reply.promise)
			.mockImplementation(() => Promise.resolve(jsonResponse({ accepted: true })))
		globalThis.fetch = fetchMock
		let canAdmit = true
		const onReplacement = vi.fn()
		const onClear = vi.fn()
		const stopRequests = bindSessionRequests(
			() => credentialCheckpoint,
			onReplacement,
			() => canAdmit,
		)
		const stopClears = onSessionCleared(onClear)
		const oldRead = api.get('/api/token')
		try {
			canAdmit = false
			await expect(api.get('/api/user/self')).rejects.toMatchObject({
				kind: 'unauthorized',
				status: 401,
			})
			expect(fetchMock).toHaveBeenCalledTimes(1)
			expect(readCredentialCheckpoint()).toBe(credentialCheckpoint)
			expect(readSessionCheckpoint()).toBe(requestCheckpoint)
			expect(onReplacement).not.toHaveBeenCalled()
			expect(onClear).not.toHaveBeenCalled()
			reply.resolve(jsonResponse({ accepted: true }))
			expect(await oldRead).toEqual({ accepted: true })
			expect(await api.getSessionProfile(credentialCheckpoint)).toEqual({ accepted: true })
			expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(['/api/token', '/api/user/self'])
			expect(readAccessToken()).toBe('fake-access-old')
			expect(readRefreshToken()).toBe('fake-refresh-old')
			expect(readCredentialCheckpoint()).toBe(credentialCheckpoint)
			expect(readSessionCheckpoint()).toBe(requestCheckpoint)
			canAdmit = true
			expect(await api.get('/api/token')).toEqual({ accepted: true })
		} finally {
			reply.resolve(jsonResponse({ accepted: true }))
			await Promise.allSettled([oldRead])
			stopRequests()
			stopClears()
		}
	})

	// Purpose：刷新必须保留用户选择的持久化方式。
	// Scenario：标签页作用域的 access token 过期，刷新轮换两个 token，重试成功。
	// Acceptance：只发生一次刷新与重试，Bearer 与请求体正确，且不留下持久化的 token 副本。
	it('轮换并重试而不把标签页会话变成持久登录', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const fetchMock = vi
			.fn()
			.mockResolvedValueOnce(jsonResponse({ code: 'INVALID_TOKEN' }, 401))
			.mockResolvedValueOnce(
				jsonResponse({
					access_token: 'fake-access-new',
					refresh_token: 'fake-refresh-new',
					expires_in: 60,
				}),
			)
			.mockResolvedValueOnce(jsonResponse({ items: ['accepted'] }))
		globalThis.fetch = fetchMock
		expect(await api.get('/api/token')).toEqual({ items: ['accepted'] })
		expect(fetchMock).toHaveBeenCalledTimes(3)
		expect(fetchMock.mock.calls[1][0]).toBe('/api/user/refresh')
		expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
			refresh_token: 'fake-refresh-old',
		})
		expect(new Headers(fetchMock.mock.calls[2][1].headers).get('authorization')).toBe(
			'Bearer fake-access-new',
		)
		expect(readRefreshToken()).toBe('fake-refresh-new')
		expect(local.length).toBe(0)
	})

	// Purpose：刷新必须重放同一条 snake_case query，而不是按页面状态重建它。
	// Scenario：一个带过滤与分页的个人日志读取收到 401，轮换后成功。
	// Acceptance：两次读取编码后的 bounds、model_name、page、size 完全一致，只有 Bearer 变化。
	it('刷新后重试同一条 snake_case 个人日志查询', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const fetchMock = vi
			.fn()
			.mockResolvedValueOnce(jsonResponse({ code: 'INVALID_TOKEN' }, 401))
			.mockResolvedValueOnce(
				jsonResponse({
					access_token: 'fake-access-new',
					refresh_token: 'fake-refresh-new',
					expires_in: 60,
				}),
			)
			.mockResolvedValueOnce(jsonResponse({ items: [], total: 0 }))
		globalThis.fetch = fetchMock
		const model = 'example/model + alias'
		const start = '2026-11-18T00:00:00Z'
		const end = '2026-11-19T00:00:00Z'

		expect(await listSelfLogs(model, start, end, 2, 7)).toEqual({ items: [], total: 0 })
		expect(fetchMock).toHaveBeenCalledTimes(3)
		const [path, firstInit] = fetchMock.mock.calls[0]
		const [retriedPath, retriedInit] = fetchMock.mock.calls[2]
		expect(retriedPath).toBe(path)
		const query = new URL(String(path), 'https://gateway.example.test').searchParams
		expect(Object.fromEntries(query)).toEqual({
			page: '2',
			size: '7',
			model_name: model,
			start,
			end,
		})
		expect(fetchMock.mock.calls[1][0]).toBe('/api/user/refresh')
		expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
			refresh_token: 'fake-refresh-old',
		})
		expect(firstInit.method).toBe('GET')
		expect(retriedInit.method).toBe('GET')
		expect(firstInit.body).toBeUndefined()
		expect(retriedInit.body).toBeUndefined()
		expect(new Headers(firstInit.headers).get('authorization')).toBe('Bearer fake-access-old')
		expect(new Headers(retriedInit.headers).get('authorization')).toBe('Bearer fake-access-new')
	})

	// Purpose：并发过期请求必须共享同一个轮换中的 refresh token。
	// Scenario：两个 401 等待同一次刷新响应。Acceptance：只刷新一次，两次重试都成功。
	it('并发过期请求共享同一次刷新', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const reply = deferred<Response>()
		const started = deferred<void>()
		let refreshes = 0
		globalThis.fetch = vi.fn().mockImplementation((url, init) => {
			if (url === '/api/user/refresh') {
				refreshes += 1
				started.resolve(undefined)
				return reply.promise
			}
			return Promise.resolve(
				new Headers(init.headers).get('authorization') === 'Bearer fake-access-new'
					? jsonResponse({ accepted: true })
					: jsonResponse({ code: 'INVALID_TOKEN' }, 401),
			)
		})
		const first = api.get('/api/token')
		const second = api.get('/api/user/self')
		await started.promise
		reply.resolve(
			jsonResponse({
				access_token: 'fake-access-new',
				refresh_token: 'fake-refresh-new',
				expires_in: 60,
			}),
		)
		expect(await Promise.all([first, second])).toEqual([{ accepted: true }, { accepted: true }])
		expect(refreshes).toBe(1)
	})

	// Purpose：待处理的刷新不得复活已被主动清除的会话。
	// Scenario：刷新响应之前发生登出。Acceptance：不写入 token，也不发出第二次清除事件。
	it('待处理的刷新完成时不复活已登出的会话', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const reply = deferred<Response>()
		const started = deferred<void>()
		globalThis.fetch = vi
			.fn()
			.mockResolvedValueOnce(jsonResponse({ code: 'INVALID_TOKEN' }, 401))
			.mockImplementationOnce(() => {
				started.resolve(undefined)
				return reply.promise
			})
		const listener = vi.fn()
		const stop = onSessionCleared(listener)
		try {
			const request = api.get('/api/token')
			const rejection = expect(request).rejects.toMatchObject({ kind: 'unauthorized' })
			await started.promise
			clearSession('logout')
			reply.resolve(
				jsonResponse({
					access_token: 'fake-access-stale',
					refresh_token: 'fake-refresh-stale',
					expires_in: 60,
				}),
			)
			await rejection
			expect(readAccessToken()).toBeNull()
			expect(local.length + tab.length).toBe(0)
			expect(listener).toHaveBeenCalledExactlyOnceWith('logout')
		} finally {
			stop()
		}
	})

	// Purpose：过期认证信息属于其原来的主体，而不是下一个主体。
	// Scenario：刷新期间另一次登录顶替了 token。Acceptance：过期请求失败，且不清除或替换新 token。
	it('面对过期刷新回复保留替代会话', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const reply = deferred<Response>()
		const started = deferred<void>()
		globalThis.fetch = vi
			.fn()
			.mockResolvedValueOnce(jsonResponse({ code: 'INVALID_TOKEN' }, 401))
			.mockImplementationOnce(() => {
				started.resolve(undefined)
				return reply.promise
			})
		const request = api.get('/api/token')
		const rejection = expect(request).rejects.toMatchObject({ kind: 'unauthorized' })
		await started.promise
		storeSessionTokens('fake-access-replacement', 'fake-refresh-replacement', 'local')
		reply.resolve(
			jsonResponse({
				access_token: 'fake-access-stale',
				refresh_token: 'fake-refresh-stale',
				expires_in: 60,
			}),
		)
		await rejection
		expect(readAccessToken()).toBe('fake-access-replacement')
		expect(readRefreshToken()).toBe('fake-refresh-replacement')
	})

	// Purpose：刷新落地后的旧修改不得以新主体的身份重放。
	// Scenario：在 token 轮换与等待中的修改继续之间排入了替代登录。
	// Acceptance：只发送了原来的修改与刷新；替代凭据保持有效。
	it('轮换后不在替代登录下重试旧的修改请求', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const write = tab.setItem.bind(tab)
		vi.spyOn(tab, 'setItem').mockImplementation((key, value) => {
			write(key, value)
			if (key === 'ferrite_refresh_token' && value === 'fake-refresh-new') {
				queueMicrotask(() =>
					storeSessionTokens('fake-access-replacement', 'fake-refresh-replacement', 'local'),
				)
			}
		})
		const fetchMock = vi
			.fn()
			.mockResolvedValueOnce(jsonResponse({ code: 'INVALID_TOKEN' }, 401))
			.mockResolvedValueOnce(
				jsonResponse({
					access_token: 'fake-access-new',
					refresh_token: 'fake-refresh-new',
					expires_in: 60,
				}),
			)
		globalThis.fetch = fetchMock
		await expect(api.post('/api/token', { name: 'old-user-mutation' })).rejects.toMatchObject({
			kind: 'unauthorized',
		})
		expect(fetchMock).toHaveBeenCalledTimes(2)
		expect(readAccessToken()).toBe('fake-access-replacement')
	})

	// Purpose：尝试认证会栅栏掉重放，但不会丢弃已消费的 refresh token。
	// Scenario：替代登录开始时 R1 刷新仍在等待；轮换成功后登录才失败。
	// Acceptance：A 保留 R2 与新 access token，旧修改不重试，A 的新工作可用 R2。
	it('尝试替代登录失败时保留同会话的刷新轮换', async () => {
		storeSessionTokens('fake-access-r1', 'fake-refresh-r1', 'session')
		const credentialCheckpoint = readCredentialCheckpoint()
		const requestCheckpoint = readSessionCheckpoint()
		const refreshReply = deferred<Response>()
		const refreshStarted = deferred<void>()
		const loginReply = deferred<Response>()
		const fetchMock = vi.fn().mockImplementation((url, init) => {
			if (url === '/api/user/refresh') {
				refreshStarted.resolve(undefined)
				return refreshReply.promise
			}
			if (url === '/api/user/login') return loginReply.promise
			return Promise.resolve(
				new Headers(init.headers).get('authorization') === 'Bearer fake-access-r2'
					? jsonResponse({ accepted: true })
					: jsonResponse({ code: 'INVALID_TOKEN' }, 401),
			)
		})
		globalThis.fetch = fetchMock
		const oldMutation = api.post('/api/token', { name: 'old-principal-mutation' })
		const rejection = expect(oldMutation).rejects.toMatchObject({ kind: 'unauthorized' })
		await refreshStarted.promise
		invalidateSessionRequests()
		expect(readCredentialCheckpoint()).toBe(credentialCheckpoint)
		expect(readSessionCheckpoint()).not.toBe(requestCheckpoint)
		const attemptingLogin = api.postPublic('/api/user/login', {
			email: 'wrong@example.test',
			password: 'fake-password',
		})
		const failedLogin = expect(attemptingLogin).rejects.toMatchObject({ kind: 'http', status: 401 })
		refreshReply.resolve(
			jsonResponse({
				access_token: 'fake-access-r2',
				refresh_token: 'fake-refresh-r2',
				expires_in: 60,
			}),
		)
		await rejection
		loginReply.resolve(jsonResponse({ code: 'INVALID_CREDENTIALS' }, 401))
		await failedLogin
		expect(readAccessToken()).toBe('fake-access-r2')
		expect(readRefreshToken()).toBe('fake-refresh-r2')
		expect(readCredentialCheckpoint()).toBe(credentialCheckpoint)
		expect(fetchMock).toHaveBeenCalledTimes(3)
		expect(fetchMock.mock.calls.filter(([url]) => url === '/api/token')).toHaveLength(1)
		expect(await api.get('/api/token')).toEqual({ accepted: true })
		expect(fetchMock.mock.calls.filter(([url]) => url === '/api/user/refresh')).toHaveLength(1)
	})

	// Purpose：重放栅栏不得在 R1 已被消费后再发起第二次刷新。
	// Scenario：被栅栏的旧修改的刷新仍在等待时，较新的同会话读取收到 401。
	// Acceptance：同一次刷新服务新的读取；只有旧修改仍被禁止重试。
	it('跨认证重试栅栏保持同一次同会话刷新', async () => {
		storeSessionTokens('fake-access-r1', 'fake-refresh-r1', 'session')
		const refreshReply = deferred<Response>()
		const refreshStarted = deferred<void>()
		const readStarted = deferred<void>()
		const fetchMock = vi.fn().mockImplementation((url, init) => {
			if (url === '/api/user/refresh') {
				refreshStarted.resolve(undefined)
				return refreshReply.promise
			}
			if (url === '/api/user/self') readStarted.resolve(undefined)
			return Promise.resolve(
				new Headers(init.headers).get('authorization') === 'Bearer fake-access-r2'
					? jsonResponse({ accepted: true })
					: jsonResponse({ code: 'INVALID_TOKEN' }, 401),
			)
		})
		globalThis.fetch = fetchMock
		const oldMutation = api.post('/api/token', { name: 'old-principal-mutation' })
		const rejection = expect(oldMutation).rejects.toMatchObject({ kind: 'unauthorized' })
		await refreshStarted.promise
		invalidateSessionRequests()
		const newRead = api.get('/api/user/self')
		await readStarted.promise
		refreshReply.resolve(
			jsonResponse({
				access_token: 'fake-access-r2',
				refresh_token: 'fake-refresh-r2',
				expires_in: 60,
			}),
		)
		await rejection
		expect(await newRead).toEqual({ accepted: true })
		expect(fetchMock.mock.calls.filter(([url]) => url === '/api/user/refresh')).toHaveLength(1)
		expect(fetchMock.mock.calls.filter(([url]) => url === '/api/token')).toHaveLength(1)
		expect(readRefreshToken()).toBe('fake-refresh-r2')
	})

	// Purpose：可选的会话标记不得让可读的已存凭据变得不可用。
	// Scenario：存在旧版凭据，但存储拒绝额外的标记写入。
	// Acceptance：受保护请求仍使用已保存的 access token 并成功。
	it('没有会话标记配额时仍能读取已保存的凭据', async () => {
		local.setItem('ferrite_access_token', 'fake-access-old')
		local.setItem('ferrite_refresh_token', 'fake-refresh-old')
		vi.spyOn(local, 'setItem').mockImplementation(() => {
			throw new Error('test storage quota')
		})
		const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ accepted: true }))
		globalThis.fetch = fetchMock
		expect(await api.get('/api/token')).toEqual({ accepted: true })
		expect(new Headers(fetchMock.mock.calls[0][1].headers).get('authorization')).toBe(
			'Bearer fake-access-old',
		)
	})
})

function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' },
	})
}

describe('HTTP 错误体与严格成功 JSON', () => {
	// Purpose：非 2xx 响应即使没有合法 JSON 也必须保留其 HTTP 分类。
	// Scenario：一个已接受的会话收到 text422、HTML503、空错误体与规范 JSON 错误。
	// Acceptance：status、kind 与安全的消息兜底都保留，且无刷新或凭据副作用。
	it.each([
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
	])('对 $label 保留 HTTP kind/status', async ({ status, contentType, body, message }) => {
		storeSessionTokens('fake-http-access', 'fake-http-refresh', 'session')
		const credentials = readCredentialCheckpoint()
		const checkpoint = readSessionCheckpoint()
		const fetchMock = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(
				new Response(body, { status, headers: { 'content-type': contentType } }),
			)
		globalThis.fetch = fetchMock

		await expect(api.get('/api/token')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'http',
			status,
			message,
		})

		expect(fetchMock).toHaveBeenCalledTimes(1)
		expect(readCredentialCheckpoint()).toBe(credentials)
		expect(readSessionCheckpoint()).toBe(checkpoint)
		expect(readAccessToken()).toBe('fake-http-access')
		expect(readRefreshToken()).toBe('fake-http-refresh')
	})

	// Purpose：诊断文本不得在界面反馈中暴露无上限的代理或错误页面。
	// Scenario：一个非 JSON 的失败响应包含很长的纯文本消息。
	// Acceptance：消息只保留有界预览，同时保留其 HTTP 状态与错误 kind。
	it('限制纯文本 HTTP 错误消息的长度', async () => {
		globalThis.fetch = vi.fn().mockResolvedValueOnce(new Response('x'.repeat(800), { status: 422 }))

		await expect(api.get('/api/token')).rejects.toMatchObject({
			kind: 'http',
			status: 422,
			message: 'x'.repeat(500),
		})
	})

	// Purpose：读取错误体失败不得抹掉已知的失败 HTTP 状态。
	// Scenario：fetch 落地一个 503 的 Response，但其 text() 随后拒绝。
	// Acceptance：调用方收到带状态兜底的 ApiError(http,503)，而不是原始的读取或解码错误。
	it('读取错误体失败时保留 HTTP 状态', async () => {
		const response = new Response('unreadable', { status: 503 })
		vi.spyOn(response, 'text').mockRejectedValueOnce(new Error('test response stream failed'))
		const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(response)
		globalThis.fetch = fetchMock

		await expect(api.get('/api/token')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'http',
			status: 503,
			message: 'HTTP 503',
		})
		expect(fetchMock).toHaveBeenCalledTimes(1)
	})

	// Purpose：宽松的 HTTP 体处理不得在还没有任何响应时就重新分类失败。
	// Scenario：fetch 本身拒绝，而不是返回 HTTP 状态。
	// Acceptance：原有传输错误与其诊断信息保留，且不伪造 HTTP 状态。
	it('fetch 失败仍归类为传输错误', async () => {
		globalThis.fetch = vi.fn().mockRejectedValueOnce(new TypeError('Test network unavailable'))

		await expect(api.get('/api/token')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'transport',
			status: undefined,
			message: 'Test network unavailable',
		})
	})

	// Purpose：宽松的 HTTP 诊断不得削弱成功响应的解码。
	// Scenario：一个 200 响应声明是 JSON，却包含畸形的 JSON 文本。
	// Acceptance：公共客户端以 decode kind 拒绝，绝不返回该文本或编造 HTTP 失败。
	it('严格拒绝畸形的成功 JSON', async () => {
		const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
			new Response('{malformed', {
				status: 200,
				headers: { 'content-type': 'application/json' },
			}),
		)
		globalThis.fetch = fetchMock

		await expect(api.get('/api/token')).rejects.toMatchObject({
			name: 'ApiError',
			kind: 'decode',
			status: undefined,
		})
		expect(fetchMock).toHaveBeenCalledTimes(1)
	})

	// Purpose：匿名认证失败必须保留 HTTP 错误，而不刷新已有凭据。
	// Scenario：postPublic 收到文本 401，而另一个已接受的会话已存储。
	// Acceptance：只发送该匿名 POST，已有身份与检查点保持不变。
	it('匿名 401 文本保持 HTTP 分类，不刷新也不清除已存会话', async () => {
		storeSessionTokens('fake-stored-access', 'fake-stored-refresh', 'local')
		const credentials = readCredentialCheckpoint()
		const checkpoint = readSessionCheckpoint()
		const fetchMock = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(new Response('Invalid credentials', { status: 401 }))
		globalThis.fetch = fetchMock

		await expect(
			api.postPublic('/api/user/login', {
				email: 'fake-user@example.test',
				password: 'fake-password',
			}),
		).rejects.toMatchObject({ kind: 'http', status: 401, message: 'Invalid credentials' })
		expect(fetchMock).toHaveBeenCalledTimes(1)
		expect(new Headers(fetchMock.mock.calls[0]![1]?.headers).get('authorization')).toBeNull()
		expect(readCredentialCheckpoint()).toBe(credentials)
		expect(readSessionCheckpoint()).toBe(checkpoint)
		expect(readAccessToken()).toBe('fake-stored-access')
		expect(readRefreshToken()).toBe('fake-stored-refresh')
	})

	// Purpose：protected 401 的处理必须排在诊断体读取之前。
	// Scenario：第一个 401 的体不可读，刷新轮换同一会话，重试返回不透明 JSON。
	// Acceptance：错误体不被消费，一次刷新与重试成功，身份与不透明字段不变。
	it('保留 protected 401 刷新而不读取其失败体', async () => {
		storeSessionTokens('fake-access-old', 'fake-refresh-old', 'session')
		const credentials = readCredentialCheckpoint()
		const checkpoint = readSessionCheckpoint()
		const unauthorized = new Response('unreadable', { status: 401 })
		const readErrorBody = vi
			.spyOn(unauthorized, 'text')
			.mockRejectedValue(new Error('test401 body stream failed'))
		const opaque = { success: false, data: { retained: true } }
		const fetchMock = vi
			.fn<typeof fetch>()
			.mockResolvedValueOnce(unauthorized)
			.mockResolvedValueOnce(
				jsonResponse({ access_token: 'fake-access-new', refresh_token: 'fake-refresh-new' }),
			)
			.mockResolvedValueOnce(jsonResponse(opaque))
		globalThis.fetch = fetchMock

		expect(await api.get('/api/token')).toEqual(opaque)
		expect(readErrorBody).not.toHaveBeenCalled()
		expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
			'/api/token',
			'/api/user/refresh',
			'/api/token',
		])
		expect(readCredentialCheckpoint()).toBe(credentials)
		expect(readSessionCheckpoint()).toBe(checkpoint)
		expect(readAccessToken()).toBe('fake-access-new')
		expect(readRefreshToken()).toBe('fake-refresh-new')
	})

	// Purpose：尽力而为的错误读取必须在 await 之后仍保持凭据栅栏。
	// Scenario：另一个公共登录顶替提交中的身份时，422 的体仍处于延迟状态。
	// Acceptance：旧请求被判为未授权，而不是以新用户身份被接受，替代凭据存活。
	it('会话替换后仍栅栏化延迟的 HTTP 错误体', async () => {
		storeSessionTokens('fake-old-access', 'fake-old-refresh', 'session')
		const credentials = readCredentialCheckpoint()
		const body = deferred<string>()
		const bodyStarted = deferred<void>()
		const response = new Response('unused', { status: 422 })
		vi.spyOn(response, 'text').mockImplementationOnce(() => {
			bodyStarted.resolve(undefined)
			return body.promise
		})
		const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(response)
		globalThis.fetch = fetchMock
		const onReplacement = vi.fn()
		const stop = bindSessionRequests(() => credentials, onReplacement)
		const request = api.get('/api/token')
		const rejection = expect(request).rejects.toMatchObject({ kind: 'unauthorized', status: 401 })
		try {
			await bodyStarted.promise
			storeSessionTokens('fake-new-access', 'fake-new-refresh', 'local')
			const replacement = readCredentialCheckpoint()
			body.resolve('Old request rejected')
			await rejection

			expect(onReplacement).toHaveBeenCalledTimes(1)
			expect(readCredentialCheckpoint()).toBe(replacement)
			expect(readAccessToken()).toBe('fake-new-access')
			expect(readRefreshToken()).toBe('fake-new-refresh')
			expect(fetchMock).toHaveBeenCalledTimes(1)
		} finally {
			body.resolve('Old request rejected')
			await Promise.allSettled([request])
			stop()
		}
	})
})

describe('当前管理 API 载荷', () => {
	// Purpose：写入成功后保留兑换处理程序真实的 quota。
	// Scenario：POST /api/user/topup 返回 {quota, success}，而不是旧版 data 信封。
	// Acceptance：适配器返回这两个字段，而不是 null 或丢失的 quota。
	it('成功兑换载荷中保留 quota', async () => {
		const payload = { quota: 500_000, success: true }
		globalThis.fetch = vi.fn().mockResolvedValue(jsonResponse(payload))
		expect(await redeemCode('test-redemption-code')).toEqual(payload)
	})

	// Purpose：设置字段是用户数据，不是传输层错误或信封标志。
	// Scenario：自由形式的偏好里包含 success=false 与一个 data 对象。
	// Acceptance：完整设置对象保留，且不编造业务错误。
	it('保留名为 success 和 data 的任意设置字段', async () => {
		const settings = {
			success: false,
			data: { editor: 'vim', displayName: 'opaque preference', maxTokens: 0 },
			notifications: true,
		}
		globalThis.fetch = vi.fn().mockResolvedValue(jsonResponse(settings))
		expect(await fetchSettings()).toEqual(settings)
	})
})
