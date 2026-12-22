import { afterEach, describe, expect, it, vi } from 'vitest'
import {
	channelModelAlias,
	channelModelConfig,
	channelModelUpstream,
	createChannel,
	listChannels,
	updateChannel,
	type ChannelCreateRequest,
	type ChannelDto,
	type ChannelUpdateRequest,
} from './channels.js'
import { jsonResponse } from '../../tests/browser-storage.js'
import catalogWire from '../../tests/fixtures/catalog-wire.json'

afterEach(() => {
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

const channel: ChannelDto = catalogWire.nullableChannel

function sentBody(): unknown {
	return JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))
}

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

describe('channel wire contract', () => {
	it('handles a valid null model list without inventing mappings', async () => {
		fetchMock = vi
			.fn<typeof fetch>()
			.mockResolvedValue(jsonResponse({ items: [channel], total: 1 }))
		vi.stubGlobal('fetch', fetchMock)
		expect((await listChannels())[0].models).toBeNull()
	})

	it('retains masked keys and the real key_count from the list response', async () => {
		const masked = { ...channel, keys: ['sk-f****tail'], key_count: 1 }
		fetchMock = vi
			.fn<typeof fetch>()
			.mockResolvedValue(jsonResponse({ items: [channel, masked], total: 2 }))
		vi.stubGlobal('fetch', fetchMock)

		const result = await listChannels()

		expect(result[0].keys).toBeNull()
		expect(result[1].keys).toEqual(['sk-f****tail'])
		expect(result[1].key_count).toBe(1)
	})

	it('sends channel update fields without weight, groups, or status', async () => {
		// 目录字段故意混入输入：传输层只应转发渠道配置。
		const body: ChannelUpdateRequest = {
			name: 'Updated channel',
			channel_type: 'anthropic',
			base_url: 'https://upstream.example.test/updated',
			keys: ['fake-new-key'],
			models: [{ alias: 'claude-public', upstream: 'claude-upstream' }],
			test_model: null,
			remark: 'updated remark',
			settings: {
				headers: { 'User-Agent': 'kymido-test/1.0' },
				baseUrl: 'https://vendor.example.test',
				maxTokens: 0,
			},
		}
		const extra = body as unknown as Record<string, unknown>
		Object.assign(extra, { weight: 9, groups: ['g'], status: 0 })
		const expected: ChannelUpdateRequest = {
			name: 'Updated channel',
			channel_type: 'anthropic',
			base_url: 'https://upstream.example.test/updated',
			keys: ['fake-new-key'],
			models: [{ alias: 'claude-public', upstream: 'claude-upstream' }],
			test_model: null,
			remark: 'updated remark',
			settings: {
				headers: { 'User-Agent': 'kymido-test/1.0' },
				baseUrl: 'https://vendor.example.test',
				maxTokens: 0,
			},
		}
		const updated: ChannelDto = {
			...channel,
			...expected,
			models: [{ alias: 'claude-public', upstream: 'claude-upstream' }],
			key_count: 2,
			keys: ['sk-f****tail', 'sk-s****tail'],
		}
		fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(updated))
		vi.stubGlobal('fetch', fetchMock)

		expect(await updateChannel(channel.key, body)).toEqual(updated)
		expect(fetchMock.mock.calls[0][0]).toBe(`/api/channel/${channel.key}`)
		expect(fetchMock.mock.calls[0][1]?.method).toBe('PUT')
		expect(sentBody()).toEqual(expected)
		const sent = sentBody() as Record<string, unknown>
		expect(sent).not.toHaveProperty('weight')
		expect(sent).not.toHaveProperty('groups')
		expect(sent).not.toHaveProperty('status')
	})

	it('creates a channel with configuration payload only', async () => {
		const body: ChannelCreateRequest = {
			name: 'Created channel',
			channel_type: 'openai-responses',
			base_url: 'https://upstream.example.test/created',
			keys: ['fake-created-key'],
			models: [{ alias: 'gpt-public', upstream: 'gpt-upstream' }],
			test_model: 'gpt-public',
			remark: 'created remark',
			settings: { headers: { 'X-Custom': '1' } },
		}
		const created: ChannelDto = {
			...channel,
			...body,
			models: [{ alias: 'gpt-public', upstream: 'gpt-upstream' }],
			key_count: 1,
			keys: ['sk-c****tail'],
		}
		fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(created))
		vi.stubGlobal('fetch', fetchMock)

		expect(await createChannel(body)).toEqual(created)
		expect(fetchMock.mock.calls[0][0]).toBe('/api/channel')
		expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')
		expect(sentBody()).toEqual(body)
	})
	it('rejects an unsupported object model container explicitly', async () => {
		fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
			jsonResponse({
				items: [{ ...channel, models: { alias: 'upstream' } }],
			}),
		)
		vi.stubGlobal('fetch', fetchMock)
		await expect(listChannels()).rejects.toMatchObject({ kind: 'decode' })
	})

	it('does not turn a malformed list envelope into an empty catalog', async () => {
		fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ unexpected: [] }))
		vi.stubGlobal('fetch', fetchMock)
		await expect(listChannels()).rejects.toMatchObject({ kind: 'decode' })
	})
})

describe('渠道模型参数', () => {
	it('读取模型条目上保存的上下文/输出/推理强度/输入类型', () => {
		const entry = {
			alias: 'm',
			upstream: 'u',
			context_window: 1000000,
			output_max: 64000,
			efforts: ['max'],
			capabilities: ['text', 'vision'],
		}
		expect(channelModelAlias(entry)).toBe('m')
		expect(channelModelUpstream(entry)).toBe('u')
		expect(channelModelConfig(entry)).toEqual({
			context_window: 1000000,
			output_max: 64000,
			efforts: ['max'],
			capabilities: ['text', 'vision'],
		})
	})

	it('裸字符串与非法字段返回空配置', () => {
		expect(channelModelConfig('m')).toEqual({})
		expect(
			channelModelConfig({ alias: 'm', context_window: -1, output_max: 'bad', efforts: [1, 'max'], capabilities: 'text' }),
		).toEqual({ efforts: ['max'] })
	})
})
