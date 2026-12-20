import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { listChannelStats, listTopUsers, listUsageTrend } from './usage.js'
import { clearSession } from './client.js'
import { jsonResponse } from '../../tests/browser-storage.js'

let fetchMock: Mock<typeof fetch>

beforeEach(() => {
	clearSession()
	fetchMock = vi.fn<typeof fetch>()
	vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
	clearSession()
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

describe('用量趋势', () => {
	it('按后端真实行形状映射裸数组，quota 原样透传', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse([
				{
					bucket: '2026-11-20',
					model_name: 'gpt-test',
					tokens: 120,
					quota: 250_000,
					calls: 3,
					latency_ms: 400,
					first_token_ms: 120,
					ft_calls: 2,
					prompt_tokens: 90,
					completion_tokens: 30,
					cached_tokens: 10,
					cache_creation_tokens: 5,
				},
			]),
		)

		expect(await listUsageTrend(7, 'day')).toEqual([
			{
				bucket: '2026-11-20',
				model_name: 'gpt-test',
				tokens: 120,
				quota: 250_000,
				calls: 3,
				latency_ms: 400,
				first_token_ms: 120,
				ft_calls: 2,
				prompt_tokens: 90,
				completion_tokens: 30,
				cached_tokens: 10,
				cache_creation_tokens: 5,
			},
		])
		const url = String(fetchMock.mock.calls[0][0])
		expect(url).toMatch(/^\/api\/log\/trend\?granularity=day&start=/)
	})

	it('接受 {items} 信封并保留模型字段', async () => {
		const row = {
			bucket: '2026-11-21T10:00:00Z',
			model_name: 'gpt-test',
			tokens: 9,
			quota: 450,
			calls: 2,
			latency_ms: 100,
			first_token_ms: 40,
			ft_calls: 1,
			prompt_tokens: 7,
			completion_tokens: 2,
			cached_tokens: 1,
			cache_creation_tokens: 3,
		}
		fetchMock.mockResolvedValueOnce(jsonResponse({ items: [row], total: 1 }))
		expect(await listUsageTrend()).toEqual([row])
	})

	it('不再把旧美元费用字段换算成 quota', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse([{ bucket: '2026-11-20', model: 'legacy', cost: 0.5, total_cost: 0.5 }]),
		)
		expect(await listUsageTrend()).toEqual([
			{
				bucket: '2026-11-20',
				model_name: '',
				tokens: 0,
				quota: 0,
				calls: 0,
				latency_ms: 0,
				first_token_ms: 0,
				ft_calls: 0,
				prompt_tokens: 0,
				completion_tokens: 0,
				cached_tokens: 0,
				cache_creation_tokens: 0,
			},
		])
	})

	it('拒绝畸形容器而非返回假空数据', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ items: {} }))
		await expect(listUsageTrend()).rejects.toMatchObject({ kind: 'decode' })
	})

	it('向上传播 HTTP 错误', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ message: 'admin only' }, 403))
		await expect(listUsageTrend()).rejects.toMatchObject({ kind: 'http', status: 403 })
	})
})

describe('用户排行', () => {
	it('映射后端行并同时发送 start 与 end 窗口参数', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse([{ name: 'user-one', tokens: 30, quota: 375_000, calls: 2 }]),
		)
		expect(await listTopUsers(50, '2026-11-01T00:00:00Z', '2026-12-01T00:00:00Z')).toEqual([
			{
				name: 'user-one',
				tokens: 30,
				quota: 375_000,
				calls: 2,
				previous_tokens: 0,
			},
		])
		const url = String(fetchMock.mock.calls[0][0])
		expect(url).toContain('by=user')
		expect(url).toContain('limit=50')
		expect(url).toContain('start=2026-11-01T00%3A00%3A00Z')
		expect(url).toContain('end=2026-12-01T00%3A00%3A00Z')
	})

	it('接受 {items} 信封', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({ items: [{ name: 'user-two', tokens: 1, quota: 2 }] }),
		)
		expect(await listTopUsers()).toEqual([
			{ name: 'user-two', tokens: 1, quota: 2, calls: 0, previous_tokens: 0 },
		])
	})
})

describe('渠道统计列表形状', () => {
	const row = {
		channel_key: 'channel-key',
		tokens: 12,
		prompt_tokens: 8,
		cached_tokens: 4,
		quota: 5,
		calls: 2,
		latency_ms: 100,
		first_token_ms: 40,
		first_token_calls: 1,
	}

	it('接受裸数组并原样透传 quota', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse([row]))
		expect(await listChannelStats()).toEqual([row])
	})

	it('接受 {items} 信封', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ items: [row] }))
		expect(await listChannelStats()).toEqual([row])
	})

	it('把缺失 items 的信封视为畸形而非空账本', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({}))
		await expect(listChannelStats()).rejects.toMatchObject({ kind: 'decode' })
	})

	it('暴露 HTTP 失败而非空聚合', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ message: 'denied' }, 403))
		await expect(listChannelStats()).rejects.toMatchObject({ kind: 'http', status: 403 })
	})
})
