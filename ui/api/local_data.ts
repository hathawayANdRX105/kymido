// 会话级的本地实现，用于 Zig 服务尚未暴露的控制台端点。
// 只有 HTTP 404/501（路由不存在）才允许走兜底；授权、
// 传输与后端失败仍然向上传播。

import { ApiError, readCredentialCheckpoint } from './client.js'

const PREFIX = 'kymido-ui-local:'

function storageKey(name: string): string {
	// 凭据检查点在登出以及每次被接受的登录时都会变化。
	// 绝不读取旧的无作用域键：它们可能属于另一个账户。
	return `${PREFIX}${encodeURIComponent(readCredentialCheckpoint())}:${name}`
}

function storage(): Storage {
	try {
		if (typeof window === 'undefined') throw new Error('browser storage unavailable')
		return window.localStorage
	} catch {
		throw new ApiError(
			'transport',
			'Local storage is unavailable; persistent local data cannot be used.',
		)
	}
}

function read<T>(name: string, seed: () => T): T {
	const store = storage()
	let cached: string | null
	try {
		cached = store.getItem(storageKey(name))
	} catch {
		throw new ApiError('transport', `Local storage could not be read for "${name}".`)
	}
	if (cached === null) return seed()
	try {
		return JSON.parse(cached) as T
	} catch {
		throw new ApiError('decode', `Stored local data for "${name}" is not valid JSON.`)
	}
}

function write<T>(name: string, value: T): void {
	const store = storage()
	try {
		store.setItem(storageKey(name), JSON.stringify(value))
	} catch {
		// 持久化失败时，调用方不得发布一个已被接受的写入。
		throw new ApiError(
			'transport',
			`Local storage could not save "${name}"; the change was not persisted.`,
		)
	}
}

export function localValue<T>(name: string, seed: () => T) {
	return {
		get: () => read(name, seed),
		set: (value: T): void => write(name, value),
	}
}

export function localCollection<T extends { key: string }>(name: string, seed: () => T[]) {
	return {
		all(): T[] {
			const value = read<T[]>(name, seed)
			if (!Array.isArray(value) || value.some((item) => !item || typeof item.key !== 'string')) {
				throw new ApiError('decode', `Stored local collection "${name}" is malformed.`)
			}
			return value
		},
		save(items: T[]): void {
			write(name, items)
		},
		upsert(item: T): T {
			return this.upsertWhere(item, (row) => row.key === item.key)
		},
		upsertWhere(item: T, matches: (row: T) => boolean): T {
			const items = this.all()
			const index = items.findIndex(matches)
			if (index < 0) items.unshift(item)
			else items[index] = item
			this.save(items)
			return item
		},
		remove(key: string): boolean {
			const items = this.all()
			const remaining = items.filter((row) => row.key !== key)
			if (remaining.length === items.length) return false
			this.save(remaining)
			return true
		},
	}
}

export async function onMissingRoute<T>(
	primary: Promise<T>,
	fallback: () => T | Promise<T>,
): Promise<T> {
	try {
		return await primary
	} catch (error) {
		if (error instanceof ApiError && (error.status === 404 || error.status === 501)) {
			return fallback()
		}
		throw error
	}
}
