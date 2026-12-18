// 控制台 HTTP 传输：当前服务端负载、会话 Bearer 注入，
// 以及 401 时的单次刷新。匿名认证调用从不轮换或清除
// 已有会话。`success` / `data` 之类的负载字段属于应用数据。

import { t } from '$i18n/index.svelte.js'
import { beginApiRequest, endApiRequest } from './activity.js'

const ACCESS_KEY = 'ferrite_access_token'
const REFRESH_KEY = 'ferrite_refresh_token'
const SESSION_MARKER_KEY = 'ferrite_session_marker'

export type ApiErrorKind = 'transport' | 'http' | 'unauthorized' | 'decode'
export type SessionPersistence = 'local' | 'session'
export type SessionClearReason = 'logout' | 'expired' | 'credentials_changed'

type SessionListener = (reason: SessionClearReason) => void
const sessionListeners = new Set<SessionListener>()
const fallbackMarkers = new WeakMap<Storage, string>()
let credentialEpoch = 0
let requestEpoch = 0

type SessionRequestScope = {
	checkpoint: () => string | null
	onReplacement: () => void
	canAdmit: () => boolean
}
let sessionRequestScope: SessionRequestScope | null = null

export class ApiError extends Error {
	readonly kind: ApiErrorKind
	readonly status?: number

	constructor(kind: ApiErrorKind, message: string, status?: number) {
		super(message)
		this.name = 'ApiError'
		this.kind = kind
		this.status = status
	}
}

function browserStorage(persistence: SessionPersistence): Storage | null {
	if (typeof window === 'undefined') return null
	try {
		return persistence === 'local' ? window.localStorage : window.sessionStorage
	} catch {
		return null
	}
}

// 从同一个存储读取两个凭据；切勿把某用户的持久 access 令牌
// 与另一用户的标签页作用域 refresh 令牌配对。
function tokenStorage(): Storage | null {
	for (const persistence of ['local', 'session'] as const) {
		const store = browserStorage(persistence)
		if (store && (store.getItem(ACCESS_KEY) || store.getItem(REFRESH_KEY))) return store
	}
	return null
}

export function readAccessToken(): string | null {
	return tokenStorage()?.getItem(ACCESS_KEY) ?? null
}

export function readRefreshToken(): string | null {
	return tokenStorage()?.getItem(REFRESH_KEY) ?? null
}

/** 会话身份在同会话令牌轮换与认证尝试后依然存活。 */
export function readCredentialCheckpoint(): string {
	const store = tokenStorage()
	if (!store) return `${credentialEpoch}:none`
	let marker = store.getItem(SESSION_MARKER_KEY) ?? fallbackMarkers.get(store)
	if (!marker) {
		marker = crypto.randomUUID()
		fallbackMarkers.set(store, marker)
		try {
			store.setItem(SESSION_MARKER_KEY, marker)
		} catch {
			// 读取已有登录不应要求为标记预留额外存储配额。
		}
	}
	const persistence = store === browserStorage('local') ? 'local' : 'session'
	return `${credentialEpoch}:${persistence}:${marker}`
}

/** 异步过渡栅栏，包含待处理的认证；并非后端的 auth_version。 */
export function readSessionCheckpoint(): string {
	return `${requestEpoch}:${readCredentialCheckpoint()}`
}

/** 在新登录尝试前为旧受保护请求设置栅栏，同时不丢弃凭据。 */
export function invalidateSessionRequests(): void {
	requestEpoch += 1
}

/** 将受保护调用绑定到已挂载入口所接受的 profile，包括 storage 事件之前。 */
export function bindSessionRequests(
	checkpoint: () => string | null,
	onReplacement: () => void,
	canAdmit: () => boolean = () => true,
): () => void {
	const scope = { checkpoint, onReplacement, canAdmit }
	sessionRequestScope = scope
	const target = typeof window === 'undefined' ? null : window
	const observeStorage = (event: StorageEvent): void => {
		if (event.storageArea !== browserStorage('local')) return
		if (event.key !== null && ![ACCESS_KEY, REFRESH_KEY, SESSION_MARKER_KEY].includes(event.key))
			return
		onReplacement()
	}
	target?.addEventListener('storage', observeStorage)
	return () => {
		target?.removeEventListener('storage', observeStorage)
		if (sessionRequestScope === scope) sessionRequestScope = null
	}
}

function removeTokens(): void {
	for (const persistence of ['local', 'session'] as const) {
		const store = browserStorage(persistence)
		if (store) fallbackMarkers.delete(store)
		store?.removeItem(ACCESS_KEY)
		store?.removeItem(REFRESH_KEY)
		store?.removeItem(SESSION_MARKER_KEY)
	}
}

/** 持久化已验证的登录并返回其自身的检查点，而非之后存储替换的检查点。 */
export function storeSessionTokens(
	access: string,
	refresh: string,
	persistence: SessionPersistence,
): string {
	const store = browserStorage(persistence)
	if (!store) throw new ApiError('transport', t('auth.storage_unavailable'))
	const epoch = ++credentialEpoch
	invalidateSessionRequests()
	refreshInFlight = null
	removeTokens()
	try {
		const marker = crypto.randomUUID()
		store.setItem(SESSION_MARKER_KEY, marker)
		store.setItem(ACCESS_KEY, access)
		store.setItem(REFRESH_KEY, refresh)
		return `${epoch}:${persistence}:${marker}`
	} catch {
		clearSession()
		throw new ApiError('transport', t('auth.storage_unavailable'))
	}
}

/** 清除凭据并通知认证入口；过期的网络回包无法撤销此操作。 */
export function clearSession(reason: SessionClearReason = 'logout'): void {
	credentialEpoch += 1
	invalidateSessionRequests()
	refreshInFlight = null
	removeTokens()
	for (const listener of sessionListeners) listener(reason)
}

/** 仅在认证入口挂载期间订阅；返回其清理函数。 */
export function onSessionCleared(listener: SessionListener): () => void {
	sessionListeners.add(listener)
	return () => sessionListeners.delete(listener)
}
type Json = Record<string, unknown>

async function parseBody(response: Response): Promise<unknown> {
	const text = await response.text()
	if (!text) return null
	try {
		return JSON.parse(text)
	} catch {
		throw new ApiError('decode', t('relay.api.decode_failed'))
	}
}

function messageOf(body: unknown, fallback: string): string {
	if (body && typeof body === 'object') {
		const message = (body as Json).message
		if (typeof message === 'string' && message.trim()) return message
		const code = (body as Json).code
		if (typeof code === 'string' && code.trim()) return code
	}
	return fallback
}

const MAX_HTTP_ERROR_MESSAGE_LENGTH = 500

async function httpErrorMessage(response: Response): Promise<string> {
	const fallback = `HTTP ${response.status}`
	try {
		const text = (await response.text()).trim()
		if (!text) return fallback
		try {
			return messageOf(JSON.parse(text), fallback)
		} catch {
			// 代理标记不是 UI 文案；纯文本诊断信息给出有界预览。
			return /<[^>]+>/.test(text) ? fallback : text.slice(0, MAX_HTTP_ERROR_MESSAGE_LENGTH)
		}
	} catch {
		// 失败的响应体流无法抹去 fetch 已交付的状态码。
		return fallback
	}
}

type RefreshFlight = {
	credentialCheckpoint: string
	refresh: string
	promise: Promise<boolean>
}

let refreshInFlight: RefreshFlight | null = null

async function refreshAccessToken(credentialCheckpoint: string): Promise<boolean> {
	const refresh = readRefreshToken()
	const store = tokenStorage()
	if (!refresh || !store || readCredentialCheckpoint() !== credentialCheckpoint) return false
	if (
		refreshInFlight?.credentialCheckpoint === credentialCheckpoint &&
		refreshInFlight.refresh === refresh
	) {
		return refreshInFlight.promise
	}
	const requestCheckpoint = readSessionCheckpoint()
	const flight: RefreshFlight = {
		credentialCheckpoint,
		refresh,
		// 将请求推迟到 flight 安装之后，包括同步 fetch 失败的情形。
		promise: Promise.resolve().then(async () => {
			try {
				if (readCredentialCheckpoint() !== credentialCheckpoint || readRefreshToken() !== refresh)
					return false
				const response = await fetch('/api/user/refresh', {
					method: 'POST',
					headers: { 'content-type': 'application/json' },
					body: JSON.stringify({ refresh_token: refresh }),
					cache: 'no-store',
				})
				if (!response.ok) return false
				const body = (await parseBody(response)) as Json | null
				const access = body?.access_token
				const nextRefresh = body?.refresh_token
				if (typeof access !== 'string' || !access) return false
				if (typeof nextRefresh !== 'string' || !nextRefresh) return false
				if (readCredentialCheckpoint() !== credentialCheckpoint || readRefreshToken() !== refresh)
					return false
				// 轮换保持在登录所在的存储；不要把标签页会话变成 "remember me"。
				store.setItem(ACCESS_KEY, access)
				store.setItem(REFRESH_KEY, nextRefresh)
				return true
			} catch {
				// 失败的老任务同样不得取消待处理的认证过渡。
				if (readSessionCheckpoint() === requestCheckpoint && readRefreshToken() === refresh)
					clearSession('expired')
				return false
			} finally {
				if (refreshInFlight === flight) refreshInFlight = null
			}
		}),
	}
	refreshInFlight = flight
	return flight.promise
}

type RequestInitLite = {
	method?: string
	body?: unknown
	signal?: AbortSignal
}

type RequestSession = {
	credentialCheckpoint: string
	requestCheckpoint: string
}
type RequestMode = 'session' | 'anonymous' | 'profile'

function assertRequestSession(session: RequestSession, mode: RequestMode): void {
	if (
		readCredentialCheckpoint() !== session.credentialCheckpoint ||
		(mode === 'session' &&
			sessionRequestScope !== null &&
			sessionRequestScope.checkpoint() !== session.credentialCheckpoint)
	) {
		// 复核可以拉取自身，但被拒绝的操作绝不以其新用户身份重放。
		sessionRequestScope?.onReplacement()
		throw new ApiError('unauthorized', t('relay.api.session_expired'), 401)
	}
}

// Include refresh retries in activity and release it on every completion path.
async function send(
	path: string,
	init: RequestInitLite,
	retry: boolean,
	mode: RequestMode = 'session',
	boundSession?: RequestSession,
): Promise<unknown> {
	const activitySequence = beginApiRequest()
	try {
		return await sendInner(path, init, retry, mode, boundSession)
	} finally {
		endApiRequest(activitySequence)
	}
}

async function sendInner(
	path: string,
	init: RequestInitLite,
	retry: boolean,
	mode: RequestMode = 'session',
	boundSession?: RequestSession,
): Promise<unknown> {
	if (mode === 'session' && !boundSession && sessionRequestScope?.canAdmit() === false) {
		// 拒绝新任务，同时不让旧响应失效，也不放弃同会话轮换。
		throw new ApiError('unauthorized', t('relay.api.session_expired'), 401)
	}
	const session =
		mode === 'anonymous'
			? null
			: (boundSession ?? {
					credentialCheckpoint: readCredentialCheckpoint(),
					requestCheckpoint: readSessionCheckpoint(),
				})
	if (session) {
		assertRequestSession(session, mode)
		if (boundSession && readSessionCheckpoint() !== session.requestCheckpoint) {
			throw new ApiError('unauthorized', t('relay.api.session_expired'), 401)
		}
	}
	const token = session ? readAccessToken() : null
	const refresh = session ? readRefreshToken() : null
	if (session) assertRequestSession(session, mode)
	const headers: Record<string, string> = { 'cache-control': 'no-cache' }
	if (token) headers.authorization = `Bearer ${token}`
	if (init.body !== undefined) headers['content-type'] = 'application/json'

	let response: Response
	try {
		response = await fetch(path, {
			method: init.method ?? 'GET',
			headers,
			body: init.body === undefined ? undefined : JSON.stringify(init.body),
			cache: 'no-store',
			signal: init.signal,
		})
	} catch (error) {
		throw new ApiError(
			'transport',
			error instanceof Error ? error.message : t('relay.api.transport_failed'),
		)
	}

	if (session) assertRequestSession(session, mode)
	if (response.status === 401 && session) {
		const sameSession = readSessionCheckpoint() === session.requestCheckpoint
		const sameCredentials = readAccessToken() === token && readRefreshToken() === refresh
		if (sameSession && !sameCredentials && retry && readAccessToken()) {
			// 同级请求已刷新该会话；使用其轮换后的凭据。
			return send(path, init, false, mode, session)
		}
		if (
			sameSession &&
			sameCredentials &&
			retry &&
			(await refreshAccessToken(session.credentialCheckpoint)) &&
			readSessionCheckpoint() === session.requestCheckpoint
		) {
			return send(path, init, false, mode, session)
		}
		if (
			readSessionCheckpoint() === session.requestCheckpoint &&
			readAccessToken() === token &&
			readRefreshToken() === refresh
		) {
			clearSession('expired')
		}
		throw new ApiError('unauthorized', t('relay.api.session_expired'), 401)
	}

	if (!response.ok) {
		const message = await httpErrorMessage(response)
		if (session) assertRequestSession(session, mode)
		throw new ApiError('http', message, response.status)
	}
	const body = await parseBody(response)
	if (session) assertRequestSession(session, mode)
	return body
}

export const api = {
	get<T>(path: string, signal?: AbortSignal): Promise<T> {
		return send(path, { signal }, true) as Promise<T>
	},
	/** 只有服务端 profile 恢复才可在 UI 接受其主体前验证凭据。 */
	getSessionProfile<T>(credentialCheckpoint: string): Promise<T> {
		return send('/api/user/self', {}, true, 'profile', {
			credentialCheckpoint,
			requestCheckpoint: readSessionCheckpoint(),
		}) as Promise<T>
	},
	post<T>(path: string, body?: unknown): Promise<T> {
		return send(path, { method: 'POST', body }, true) as Promise<T>
	},
	/** 认证操作拥有各自的 401 错误，且从不刷新已有会话。 */
	postPublic<T>(path: string, body?: unknown): Promise<T> {
		return send(path, { method: 'POST', body }, false, 'anonymous') as Promise<T>
	},
	put<T>(path: string, body?: unknown): Promise<T> {
		return send(path, { method: 'PUT', body }, true) as Promise<T>
	},
	delete<T>(path: string): Promise<T> {
		return send(path, { method: 'DELETE' }, true) as Promise<T>
	},
}

export function errorMessage(error: unknown): string {
	if (error instanceof ApiError) return error.message
	if (error instanceof Error) return error.message
	return String(error)
}
