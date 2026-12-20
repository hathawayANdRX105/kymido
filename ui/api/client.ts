// 控制台 HTTP 传输：会话 Bearer 注入、错误分类与会话清除。
//
// 本地单用户模式的认证桩接受任意 Bearer 且永不返回 401：这里没有
// 刷新端点，也不维护跨请求的会话栅栏。`success` / `data` 之类的
// 负载字段属于应用数据，传输层不解读它们。

import { t } from '$i18n/index.svelte.js'
import { beginApiRequest, endApiRequest } from './activity.js'

const ACCESS_KEY = 'ferrite_access_token'
const REFRESH_KEY = 'ferrite_refresh_token'

export type ApiErrorKind = 'transport' | 'http' | 'unauthorized' | 'decode'
export type SessionPersistence = 'local' | 'session'
export type SessionClearReason = 'logout' | 'expired'

type SessionListener = (reason: SessionClearReason) => void
const sessionListeners = new Set<SessionListener>()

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

// 从同一个存储读取凭据；不把不同存储里的 access/refresh 令牌配对。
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

function removeTokens(): void {
	for (const persistence of ['local', 'session'] as const) {
		const store = browserStorage(persistence)
		store?.removeItem(ACCESS_KEY)
		store?.removeItem(REFRESH_KEY)
	}
}

/** 持久化会话凭据；`refresh` 可为空字符串（本地开发令牌）。 */
export function storeSessionTokens(
	access: string,
	refresh: string,
	persistence: SessionPersistence,
): void {
	const store = browserStorage(persistence)
	if (!store) throw new ApiError('transport', t('auth.storage_unavailable'))
	removeTokens()
	try {
		store.setItem(ACCESS_KEY, access)
		if (refresh) store.setItem(REFRESH_KEY, refresh)
	} catch {
		clearSession()
		throw new ApiError('transport', t('auth.storage_unavailable'))
	}
}

/** 清除凭据并通知订阅者（外壳据此重置会话状态）。 */
export function clearSession(reason: SessionClearReason = 'logout'): void {
	removeTokens()
	for (const listener of sessionListeners) listener(reason)
}

/** 订阅会话清除；返回其清理函数。 */
export function onSessionCleared(listener: SessionListener): () => void {
	sessionListeners.add(listener)
	return () => sessionListeners.delete(listener)
}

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
		const message = (body as Record<string, unknown>).message
		if (typeof message === 'string' && message.trim()) return message
		const code = (body as Record<string, unknown>).code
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

type RequestInitLite = {
	method?: string
	body?: unknown
	signal?: AbortSignal
}

async function send(path: string, init: RequestInitLite): Promise<unknown> {
	const activitySequence = beginApiRequest()
	try {
		const headers: Record<string, string> = { 'cache-control': 'no-cache' }
		const token = readAccessToken()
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

		if (response.status === 401) {
			clearSession('expired')
			throw new ApiError('unauthorized', t('relay.api.session_expired'), 401)
		}
		if (!response.ok) {
			throw new ApiError('http', await httpErrorMessage(response), response.status)
		}
		return await parseBody(response)
	} finally {
		endApiRequest(activitySequence)
	}
}

export const api = {
	get<T>(path: string, signal?: AbortSignal): Promise<T> {
		return send(path, { signal }) as Promise<T>
	},
	post<T>(path: string, body?: unknown): Promise<T> {
		return send(path, { method: 'POST', body }) as Promise<T>
	},
	put<T>(path: string, body?: unknown): Promise<T> {
		return send(path, { method: 'PUT', body }) as Promise<T>
	},
	delete<T>(path: string): Promise<T> {
		return send(path, { method: 'DELETE' }) as Promise<T>
	},
}

export function errorMessage(error: unknown): string {
	if (error instanceof ApiError) return error.message
	if (error instanceof Error) return error.message
	return String(error)
}
