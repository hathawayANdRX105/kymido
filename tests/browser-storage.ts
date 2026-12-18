// 仅供测试用的浏览器存储；这些测试里的凭据都是显式的假值。
export class MemoryStorage implements Storage {
	#values = new Map<string, string>()
	get length(): number {
		return this.#values.size
	}
	clear(): void {
		this.#values.clear()
	}
	getItem(key: string): string | null {
		return this.#values.get(key) ?? null
	}
	key(index: number): string | null {
		return [...this.#values.keys()][index] ?? null
	}
	removeItem(key: string): void {
		this.#values.delete(key)
	}
	setItem(key: string, value: string): void {
		this.#values.set(key, String(value))
	}
}

// 存储写入与跨标签页通知是分开的，与浏览器里一致。
export class MemoryWindow extends EventTarget {
	localStorage = new MemoryStorage()
	sessionStorage = new MemoryStorage()

	dispatchStorageEvent(key: string | null, storageArea: Storage = this.localStorage): void {
		const event = new Event('storage')
		Object.defineProperties(event, {
			key: { value: key },
			storageArea: { value: storageArea },
		})
		this.dispatchEvent(event)
	}
}

export function deferred<T>(): { promise: Promise<T>; resolve: (value: T) => void } {
	let resolve!: (value: T) => void
	const promise = new Promise<T>((done) => {
		resolve = done
	})
	return { promise, resolve }
}

export function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' },
	})
}
