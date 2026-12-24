import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
	listPresets: vi.fn(),
	createPreset: vi.fn(),
	updatePreset: vi.fn(),
	deletePreset: vi.fn(),
	errorMessage: (error: unknown) => (error instanceof Error ? error.message : String(error)),
}))

vi.mock('$api', () => mocks)

import { PresetsStore } from './hooks.svelte.js'
import type { PresetDto } from '$api'

function row(key: string): PresetDto {
	return {
		key,
		kind: 'channels.headers',
		name: key,
		body: '{}',
		format: 'headers',
		created_at: '',
		updated_at: '',
	}
}

beforeEach(() => {
	mocks.listPresets.mockReset()
	mocks.createPreset.mockReset()
	mocks.updatePreset.mockReset()
	mocks.deletePreset.mockReset()
})

describe('PresetsStore', () => {
	it('load 按 kind 拉取并填充列表', async () => {
		mocks.listPresets.mockResolvedValueOnce([row('a')])
		const store = new PresetsStore()

		await store.load('channels.headers')

		expect(mocks.listPresets).toHaveBeenCalledWith('channels.headers')
		expect(store.items).toEqual([row('a')])
		expect(store.loading).toBe(false)
		expect(store.error).toBeNull()
	})

	it('create 提交后按当前 kind 重新加载', async () => {
		mocks.listPresets.mockResolvedValueOnce([])
		const store = new PresetsStore()
		await store.load('channels.headers')
		mocks.createPreset.mockResolvedValueOnce(row('new'))
		mocks.listPresets.mockResolvedValueOnce([row('new')])

		await store.create({ kind: 'channels.headers', name: 'new', body: '{"a":"b"}' })

		expect(mocks.createPreset).toHaveBeenCalledWith({
			kind: 'channels.headers',
			name: 'new',
			body: '{"a":"b"}',
		})
		expect(mocks.listPresets).toHaveBeenLastCalledWith('channels.headers')
		expect(store.items).toEqual([row('new')])
	})

	it('update 与 remove 调用对应端点并重新加载', async () => {
		mocks.listPresets.mockResolvedValue([])
		const store = new PresetsStore()
		await store.load('channels.headers')
		mocks.updatePreset.mockResolvedValueOnce(row('a'))
		mocks.deletePreset.mockResolvedValueOnce(undefined)

		await store.update('a', { name: 'renamed' })
		expect(mocks.updatePreset).toHaveBeenCalledWith('a', { name: 'renamed' })
		await store.remove('a')
		expect(mocks.deletePreset).toHaveBeenCalledWith('a')
		expect(mocks.listPresets).toHaveBeenCalledTimes(3)
		expect(mocks.listPresets).toHaveBeenLastCalledWith('channels.headers')
	})

	it('加载失败进入错误态并结束 loading', async () => {
		mocks.listPresets.mockRejectedValueOnce(new Error('boom'))
		const store = new PresetsStore()

		await store.load('channels.headers')

		expect(store.error).toBe('boom')
		expect(store.loading).toBe(false)
		expect(store.items).toEqual([])
	})

	it('过期响应不覆盖新 kind 的列表', async () => {
		let resolveFirst!: (rows: PresetDto[]) => void
		mocks.listPresets.mockImplementationOnce(
			() => new Promise<PresetDto[]>((resolve) => (resolveFirst = resolve)),
		)
		const store = new PresetsStore()
		const first = store.load('old')
		mocks.listPresets.mockResolvedValueOnce([row('b')])
		await store.load('new')

		resolveFirst([row('a')])
		await first

		expect(store.items).toEqual([row('b')])
	})
})
