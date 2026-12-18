import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { createAlias, listAliases, updateAlias } from './aliases.js'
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

function request(index = 0): { path: string; init?: RequestInit } {
	const [input, init] = fetchMock.mock.calls[index]!
	return { path: String(input), init }
}

function sentBody(index = 0): unknown {
	return JSON.parse(String(request(index).init?.body))
}

const aliasWire = {
	key: 'alias-one',
	name: 'gpt-public',
	description: 'public alias',
	owner: 'admin',
	model_type: 'chat',
	base_url: 'https://vendor.example.test/v1',
	llm_icon: 'openai',
	upstream: 'gpt-upstream',
	masked_key: 'sk-f****tail',
	capabilities: ['vision', 'tools'],
	speed: 3,
	rating: { quality: 5 },
	max_tokens: 128_000,
	is_vision: true,
	is_tool: true,
	input_per_1k: 1.5,
	output_per_1k: 2.5,
	multiplier: 1.2,
	context_window: 128_000,
	status: 1,
	created_at: '2026-11-21T00:00:00Z',
	updated_at: '2026-11-21T00:00:00Z',
}

describe('alias write and read contract', () => {
	it('creates an alias without stripping owner, credentials, access or pricing fields', async () => {
		const body = {
			name: aliasWire.name,
			description: aliasWire.description,
			owner: aliasWire.owner,
			api_key: 'fake-api-key',
			model_type: aliasWire.model_type,
			base_url: aliasWire.base_url,
			llm_icon: aliasWire.llm_icon,
			capabilities: aliasWire.capabilities,
			speed: aliasWire.speed,
			rating: aliasWire.rating,
			max_tokens: aliasWire.max_tokens,
			is_vision: aliasWire.is_vision,
			is_tool: aliasWire.is_tool,
			input_per_1k: aliasWire.input_per_1k,
			output_per_1k: aliasWire.output_per_1k,
			multiplier: aliasWire.multiplier,
			context_window: aliasWire.context_window,
			status: aliasWire.status,
			upstream: aliasWire.upstream,
		}
		fetchMock.mockResolvedValueOnce(jsonResponse(aliasWire))

		const result = await createAlias(body)

		expect(request()).toMatchObject({
			path: '/api/models',
			init: { method: 'POST' },
		})
		expect(sentBody()).toEqual(body)
		expect(result).toMatchObject(aliasWire)
		expect(result).not.toHaveProperty('api_key')
	})

	it('updates the complete alias payload and keeps base_url distinct from upstream', async () => {
		const body = {
			name: 'gpt-renamed',
			description: 'renamed alias',
			owner: 'team',
			model_type: aliasWire.model_type,
			base_url: 'https://vendor.example.test/v2',
			llm_icon: 'deepseek',
			capabilities: aliasWire.capabilities,
			speed: 4,
			rating: aliasWire.rating,
			max_tokens: 64_000,
			is_vision: false,
			is_tool: true,
			input_per_1k: 2,
			output_per_1k: 3,
			multiplier: 1.5,
			context_window: 64_000,
			status: 0,
			upstream: 'gpt-new-upstream',
		}
		fetchMock.mockResolvedValueOnce(jsonResponse({ ...aliasWire, ...body }))

		const result = await updateAlias(aliasWire.key, body)

		expect(request()).toMatchObject({
			path: `/api/models/${aliasWire.key}`,
			init: { method: 'PUT' },
		})
		expect(sentBody()).toEqual(body)
		expect(result).toMatchObject({ ...body, key: aliasWire.key })
		expect(result.base_url).not.toBe(result.upstream)
	})
	it('保留 llm_icon 的显式 null 清除值', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ ...aliasWire, llm_icon: null }))
		const result = await updateAlias(aliasWire.key, { llm_icon: null })

		expect(sentBody()).toEqual({ llm_icon: null })
		expect(result.llm_icon).toBeNull()
	})

	it('分页读取完整别名列表并保留 masked_key', async () => {
		fetchMock
			.mockResolvedValueOnce(jsonResponse({ items: [aliasWire], total: 2 }))
			.mockResolvedValueOnce(
				jsonResponse({ items: [{ ...aliasWire, key: 'alias-two' }], total: 2 }),
			)

		const result = await listAliases()

		expect(request().path).toBe('/api/models?page=1&size=100')
		expect(request(1).path).toBe('/api/models?page=2&size=100')
		expect(result).toHaveLength(2)
		expect(result[0]).toMatchObject(aliasWire)
		expect(result[1]?.key).toBe('alias-two')
	})

	it('round-trips alias routing configuration without changing its layers', async () => {
		const routing = {
			strategy: 'context' as const,
			tiers: [
				{
					id: 'context-32k',
					priority: 0,
					context_window: 32_000,
					selector: 'round_robin' as const,
					routes: [{ channel_key: 'channel-primary', upstream_model: 'gpt-upstream', weight: 7 }],
				},
			],
		}
		fetchMock.mockResolvedValueOnce(jsonResponse({ ...aliasWire, routing }))

		const updated = await updateAlias(aliasWire.key, { routing })

		expect(sentBody()).toEqual({ routing })
		expect(updated.routing).toEqual(routing)
	})
})
