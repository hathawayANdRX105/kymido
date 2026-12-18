import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, clearSession, storeSessionTokens } from './client.js'
import { localCollection, localValue, onMissingRoute } from './local_data.js'
import { MemoryStorage, MemoryWindow } from '../../tests/browser-storage.js'

let browser: MemoryWindow

beforeEach(() => {
	browser = new MemoryWindow()
	vi.stubGlobal('window', browser)
	clearSession()
	storeSessionTokens('fake-user-a-access', 'fake-user-a-refresh', 'session')
})

afterEach(() => {
	clearSession()
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

function login(user: string): void {
	storeSessionTokens(`fake-${user}-access`, `fake-${user}-refresh`, 'session')
}

class FailingStorage extends MemoryStorage {
	override setItem(_key: string, _value: string): void {
		throw new Error('quota exceeded')
	}
}

describe('按会话隔离的本地数据', () => {
	it('在同一次登录内存活，登出或换账号后不再可见', () => {
		const rows = localCollection<{ key: string; value: string }>('business-rows', () => [
			{ key: 'seed', value: 'seed' },
		])
		rows.upsert({ key: 'a-only', value: 'account A' })
		expect(rows.all()).toEqual([
			{ key: 'a-only', value: 'account A' },
			{ key: 'seed', value: 'seed' },
		])

		clearSession()
		expect(rows.all()).toEqual([{ key: 'seed', value: 'seed' }])

		login('a-again')
		expect(rows.all()).toEqual([{ key: 'seed', value: 'seed' }])

		login('b')
		rows.upsert({ key: 'b-only', value: 'account B' })
		expect(rows.all().map((row) => row.key)).toEqual(['b-only', 'seed'])
		expect(rows.all()).not.toContainEqual({ key: 'a-only', value: 'account A' })
	})

	it('相同凭据重新登录时数据仍然隔离', () => {
		const value = localValue<number>('counter', () => 0)
		value.set(7)
		expect(value.get()).toBe(7)

		login('a')
		expect(value.get()).toBe(0)
	})

	it('数值写入无法持久化时抛错且不返回已接受的值', () => {
		const value = localValue<{ saved: boolean }>('value', () => ({ saved: false }))
		browser.localStorage = new FailingStorage()

		expect(() => value.set({ saved: true })).toThrowError(
			expect.objectContaining({ kind: 'transport' }),
		)
		expect(value.get()).toEqual({ saved: false })
	})

	it('集合写入失败时抛错且已持久化的集合保持不变', () => {
		const rows = localCollection<{ key: string }>('rows', () => [{ key: 'seed' }])
		browser.localStorage = new FailingStorage()

		expect(() => rows.upsert({ key: 'not-saved' })).toThrowError(
			expect.objectContaining({ kind: 'transport' }),
		)
		expect(rows.all()).toEqual([{ key: 'seed' }])
	})

	it('浏览器 localStorage 不可用时显式失败', () => {
		const value = localValue<string>('value', () => 'seed')
		vi.stubGlobal('window', undefined)
		expect(() => value.get()).toThrowError(expect.objectContaining({ status: undefined }))
		expect(() => value.set('new')).toThrowError(ApiError)
	})
})

describe('缺失路由回退边界', () => {
	it('仅对 404 与 501 使用持久化回退', async () => {
		const value = localValue<number>('fallback', () => 10)
		for (const status of [404, 501]) {
			value.set(status)
			const result = await onMissingRoute(
				Promise.reject(new ApiError('http', 'missing', status)),
				() => value.get(),
			)
			expect(result).toBe(status)
		}
	})

	it.each([403, 409, 500])('不用回退数据掩盖 HTTP %i', async (status) => {
		const fallback = vi.fn(() => 'fallback')
		await expect(
			onMissingRoute(Promise.reject(new ApiError('http', 'rejected', status)), fallback),
		).rejects.toMatchObject({ status })
		expect(fallback).not.toHaveBeenCalled()
	})

	it('不吞掉本地持久化失败', async () => {
		const value = localValue<number>('fallback', () => 0)
		browser.localStorage = new FailingStorage()
		await expect(
			onMissingRoute(Promise.reject(new ApiError('http', 'missing', 404)), () => value.set(1)),
		).rejects.toMatchObject({ kind: 'transport' })
	})
})
