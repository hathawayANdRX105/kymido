import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import {
	getSelfStat,
	listChannelStats,
	listSelfLogs,
	listTopUsers,
	listUsageTrend,
} from './usage.js'
import { listLeaderboard } from './leaderboard.js'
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

describe('用量趋势与排行适配器', () => {
	it('映射裸 Zig 每日趋势数组且不丢失汇总', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse([
				{ day: '2026-11-20', total_tokens: 120, total_cost: 0.5 },
				{ day: '2026-11-21', total_tokens: 80, total_cost: 0.2 },
			]),
		)

		expect(await listUsageTrend(7, 'day')).toEqual([
			{
				bucket: '2026-11-20',
				model_name: '',
				tokens: 120,
				quota: 250_000,
				calls: 0,
				latency_ms: 0,
				first_token_ms: 0,
				ft_calls: 0,
				prompt_tokens: 0,
				completion_tokens: 0,
				cached_tokens: 0,
				cache_creation_tokens: 0,
			},
			{
				bucket: '2026-11-21',
				model_name: '',
				tokens: 80,
				quota: 100_000,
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
		expect(fetchMock.mock.calls[0][0]).toMatch(/^\/api\/log\/trend\?granularity=day&start=/)
	})

	it('接受 Ferrite trend items 信封且不覆盖其模型字段', async () => {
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

	it('映射裸 Zig 的用户榜与模型榜数组', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse([{ name: 'user-one', total_tokens: 30, total_cost: 0.75 }]),
		)
		expect(await listTopUsers(50)).toEqual([
			{
				name: 'user-one',
				tokens: 30,
				quota: 375_000,
				calls: 0,
				previous_tokens: 0,
			},
		])

		fetchMock.mockResolvedValueOnce(
			jsonResponse([{ name: 'model-one', total_tokens: 12, total_cost: 0.1 }]),
		)
		expect(await listLeaderboard('model', 20)).toEqual([
			{
				name: 'model-one',
				tokens: 12,
				quota: 50_000,
				calls: 0,
				previous_tokens: 0,
			},
		])
	})

	it('接受 Ferrite 的 top items 信封', async () => {
		const row = {
			name: 'model-one',
			tokens: 12,
			quota: 50_000,
			calls: 3,
			previous_tokens: 8,
		}
		fetchMock.mockResolvedValueOnce(jsonResponse({ items: [row] }))
		expect(await listLeaderboard()).toEqual([row])
	})

	it('拒绝畸形的 trend/top 容器而非返回假空数据', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ items: {} }))
		await expect(listUsageTrend()).rejects.toMatchObject({ kind: 'decode' })

		fetchMock.mockResolvedValueOnce(jsonResponse({ unexpected: [] }))
		await expect(listLeaderboard()).rejects.toMatchObject({ kind: 'decode' })
	})

	it('向上传播用量 HTTP 错误', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ message: 'admin only' }, 403))
		await expect(listUsageTrend()).rejects.toMatchObject({ status: 403 })
	})
})

describe('个人用量日志与统计映射', () => {
	it('把 Zig 用量行映射为非空的模型/渠道与有限数值字段', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({
				items: [
					{
						id: 'log-a-1',
						model: 'gpt-zig',
						prompt: 7,
						completion: 5,
						total_tokens: 12,
						cost: 0.5,
						duration_ms: 240,
						created_at: '2026-11-21T08:00:00Z',
					},
				],
				total: 1,
				page: 2,
				size: 20,
			}),
		)

		const result = await listSelfLogs('gpt-zig', undefined, undefined, 2, 20)

		expect(result.total).toBe(1)
		expect(result.items).toHaveLength(1)
		const row = result.items[0]
		expect(row).toMatchObject({
			id: 'log-a-1',
			model_name: 'gpt-zig',
			channel_name: '—',
			prompt_tokens: 7,
			completion_tokens: 5,
			quota: 250_000,
			use_time_ms: 240,
			created_at: '2026-11-21T08:00:00Z',
		})
		expect(row.model_name).not.toBe('')
		expect(row.channel_name).not.toBe('')
		expect(Object.values(row)).not.toContain(undefined)
		expect(
			Object.values(row).some((value) => typeof value === 'number' && Number.isNaN(value)),
		).toBe(false)
		expect(fetchMock.mock.calls[0][0]).toBe('/api/log/self?page=2&size=20&model_name=gpt-zig')
	})

	it('Zig 缺失 model/channel 时使用显式未知标记', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({
				items: [
					{
						id: 'log-b-1',
						prompt: 1,
						completion: 1,
						total_tokens: 2,
						cost: 'invalid',
						duration_ms: 1,
						created_at: 'now',
					},
				],
				total: 1,
			}),
		)
		const [row] = (await listSelfLogs()).items
		expect(row).toMatchObject({ model_name: '—', channel_name: '—', quota: 0 })
		expect(Object.values(row)).not.toContain(undefined)
	})

	it('Zig 行回退到存储的 token 与渠道键', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({
				items: [
					{
						id: 'log-c-1',
						model: 'model-zig',
						token_key: 'tok-zig',
						channel_key: 'ch-zig',
						prompt: 1,
						completion: 1,
						total_tokens: 2,
						cost: 0,
						duration_ms: 1,
						created_at: 'now',
					},
				],
				total: 1,
			}),
		)
		const [row] = (await listSelfLogs()).items
		expect(row).toMatchObject({ token_name: 'tok-zig', channel_name: 'ch-zig' })
	})

	it('拒绝缺失或空 id 的日志行而非伪造键', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({
				items: [
					{
						prompt: 1,
						completion: 1,
						total_tokens: 2,
						cost: 0,
						duration_ms: 1,
						created_at: '2026-11-21T08:00:00Z',
					},
				],
				total: 1,
			}),
		)
		await expect(listSelfLogs()).rejects.toMatchObject({ kind: 'decode' })

		fetchMock.mockResolvedValueOnce(
			jsonResponse({
				items: [
					{
						id: '',
						prompt: 1,
						completion: 1,
						total_tokens: 2,
						cost: 0,
						duration_ms: 1,
						created_at: '2026-11-21T08:00:00Z',
					},
				],
				total: 1,
			}),
		)
		await expect(listSelfLogs()).rejects.toMatchObject({ kind: 'decode' })
	})

	it('保留更全的 Ferrite 日志字段与布尔流式状态', async () => {
		const row = {
			id: '99',
			log_type: 2,
			user_key: 'u1',
			username: 'alice',
			token_name: 'token',
			channel_name: 'upstream',
			model_name: 'gpt-ferrite',
			prompt_tokens: 2,
			completion_tokens: 3,
			total_tokens: 5,
			cached_tokens: 4,
			cache_creation_tokens: 5,
			reasoning_tokens: 6,
			quota: 700,
			use_time_ms: 80,
			first_token_ms: 20,
			is_stream: true,
			ip: '127.0.0.1',
			request_id: 'r1',
			status_code: 200,
			finish_reason: 'stop',
			client_type: 'opencode',
			reasoning_effort: 'high',
			created_at: '2026-11-21T08:00:00Z',
		}
		fetchMock.mockResolvedValueOnce(jsonResponse({ items: [row], total: 1 }))
		expect((await listSelfLogs()).items[0]).toEqual(row)
	})

	it('映射 Zig total_cost/requests/tokens 且不臆造 rpm/tpm', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({ total_cost: 1.25, total_requests: 3, total_tokens: 300 }),
		)
		expect(await getSelfStat()).toEqual({
			quota: 625_000,
			requests: 3,
			rpm: 0,
			tpm: 0,
		})
	})

	it('保留 Ferrite 统计字段', async () => {
		const stat = { quota: 900, requests: 2, rpm: 1, tpm: 4 }
		fetchMock.mockResolvedValueOnce(jsonResponse(stat))
		expect(await getSelfStat()).toEqual(stat)
	})

	it('拒绝畸形的个人日志信封与统计体', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ unexpected: [] }))
		await expect(listSelfLogs()).rejects.toMatchObject({ kind: 'decode' })

		fetchMock.mockResolvedValueOnce(jsonResponse([]))
		await expect(getSelfStat()).rejects.toMatchObject({ kind: 'decode' })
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

	it('接受 Ferrite items 信封', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ items: [row] }))
		expect(await listChannelStats()).toEqual([row])
	})

	it('接受裸 Zig 风格的渠道聚合数组', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse([row]))
		expect(await listChannelStats()).toEqual([row])
	})

	it('把缺失 items 信封视为畸形而非空账本', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({}))
		await expect(listChannelStats()).rejects.toMatchObject({ kind: 'decode' })
	})

	it('暴露 HTTP 失败而非空聚合', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ message: 'denied' }, 403))
		await expect(listChannelStats()).rejects.toMatchObject({ status: 403 })
	})
})
