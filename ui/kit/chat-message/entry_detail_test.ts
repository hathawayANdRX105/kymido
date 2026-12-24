import { describe, expect, it } from 'vitest'
import { EntryDetail } from './entry_detail.svelte.js'

describe('历史条目按需全文加载', () => {
	it('load 成功：full 为全文，loading/failed 复位', async () => {
		let calls = 0
		const detail = new EntryDetail(2, async (seq) => {
			calls += 1
			return { kind: 'reasoning', text: `full-${seq}` }
		})
		expect(detail.full).toBeNull()
		await detail.load()
		expect(calls).toBe(1)
		expect(detail.full).toBe('full-2')
		expect(detail.failed).toBe(false)
		expect(detail.loading).toBe(false)
	})

	it('详情为空或请求抛错：failed=true，重试成功后恢复', async () => {
		let attempt = 0
		const detail = new EntryDetail(5, async () => {
			attempt += 1
			if (attempt === 1) return null
			if (attempt === 2) throw new Error('boom')
			return { kind: 'text', text: 'retry ok' }
		})
		await detail.load()
		expect(detail.failed).toBe(true)
		expect(detail.full).toBeNull()
		await detail.load()
		expect(detail.failed).toBe(true)
		await detail.load()
		expect(detail.failed).toBe(false)
		expect(detail.full).toBe('retry ok')
	})

	it('没有 seq 或 loader：不发请求，也不标失败', async () => {
		let calls = 0
		const noSeq = new EntryDetail(undefined, async () => {
			calls += 1
			return { text: 'x' }
		})
		await noSeq.load()
		const noLoader = new EntryDetail(3, undefined)
		await noLoader.load()
		expect(calls).toBe(0)
		expect(noSeq.failed).toBe(false)
		expect(noLoader.failed).toBe(false)
	})
})
