import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { createToken, listTokens, regenerateToken, updateToken } from './tokens.js'
import { tokenRequestToWire } from './kymido_compat.js'
import { clearSession, storeSessionTokens } from './client.js'
import { jsonResponse, MemoryWindow } from '../../tests/browser-storage.js'

const tokenKey = '00000000-0000-4000-8000-000000000041'
const userKey = '00000000-0000-4000-8000-000000000042'
const tokenWire = {
	key: tokenKey,
	user_key: userKey,
	name: 'accepted token',
	key_preview: 'sk-test****fake',
	quota: 250_000,
	unlimited_quota: false,
	used_quota: 12,
	status: 1,
	created_at: '2026-11-21T00:00:00Z',
}
const tokenDto = {
	key: tokenWire.key,
	user_key: userKey,
	name: tokenWire.name,
	key_preview: tokenWire.key_preview,
	quota: tokenWire.quota,
	unlimited_quota: tokenWire.unlimited_quota,
	used_quota: tokenWire.used_quota,
	expires_at: null,
	status: tokenWire.status,
	created_at: tokenWire.created_at,
}

let fetchMock: Mock<typeof fetch>

beforeEach(() => {
	vi.stubGlobal('window', new MemoryWindow())
	clearSession()
	storeSessionTokens('fake-token-access', 'fake-token-refresh', 'session')
	fetchMock = vi.fn<typeof fetch>()
	vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
	clearSession()
	vi.unstubAllGlobals()
	vi.restoreAllMocks()
})

function request(index: number): { path: string; init?: RequestInit } {
	const [input, init] = fetchMock.mock.calls[index]!
	return { path: String(input), init }
}

function sentBody(index: number): Record<string, unknown> {
	return JSON.parse(String(request(index).init?.body)) as Record<string, unknown>
}

describe('token request wire contract', () => {
	it('serializes unlimited_quota as JSON booleans in both states', () => {
		expect(
			tokenRequestToWire({
				name: 'limited',
				quota: 500,
				unlimited_quota: false,
			}),
		).toEqual({
			name: 'limited',
			quota: 500,
			unlimited_quota: false,
		})
		expect(tokenRequestToWire({ name: 'unlimited', unlimited_quota: true })).toEqual({
			name: 'unlimited',
			quota: 0,
			unlimited_quota: true,
		})
	})

	it('keeps omission distinct from explicit expiry clears', () => {
		expect(tokenRequestToWire({ name: 'name only' })).toEqual({
			name: 'name only',
		})
		expect(tokenRequestToWire({ name: 'explicit clear', expires_at: null })).toEqual({
			name: 'explicit clear',
			expires_at: null,
		})
	})

	it('forwards a non-null expiry to the backend instead of dropping it', () => {
		expect(
			tokenRequestToWire({
				name: 'expiring',
				expires_at: '2027-01-01T00:00:00Z',
			}),
		).toEqual({
			name: 'expiring',
			expires_at: '2027-01-01T00:00:00Z',
		})
	})

	it('rejects a numeric unlimited flag and a nonzero unlimited quota', () => {
		expect(() => tokenRequestToWire({ name: 'bad', unlimited_quota: 1 })).toThrowError(
			expect.objectContaining({ status: 422 }),
		)
		expect(() => tokenRequestToWire({ name: 'bad', unlimited_quota: true, quota: 1 })).toThrowError(
			expect.objectContaining({ status: 422 }),
		)
	})
})

describe('token create and update adapters', () => {
	it('creates a token with a boolean quota flag and returns its one-time plaintext', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({ plaintext: 'sk-fake-created', token: tokenWire }),
		)

		const result = await createToken({
			name: 'created',
			quota: 0,
			unlimited_quota: true,
			expires_at: null,
		})

		expect(result).toEqual({ plaintext: 'sk-fake-created', token: tokenDto })
		expect(request(0).path).toBe('/api/token')
		expect(request(0).init?.method).toBe('POST')
		expect(sentBody(0)).toEqual({
			name: 'created',
			quota: 0,
			unlimited_quota: true,
			expires_at: null,
		})
		expect(typeof sentBody(0).unlimited_quota).toBe('boolean')
	})

	it('does not invent a plaintext when creation returns a malformed result', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ token: tokenWire }))
		await expect(createToken({ name: 'broken' })).rejects.toMatchObject({
			kind: 'decode',
		})
	})

	it('propagates a real update failure instead of returning the submitted row', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ message: 'token update rejected' }, 422))
		await expect(updateToken(tokenKey, { name: 'rejected' })).rejects.toMatchObject({ status: 422 })
	})
})

describe('token list', () => {
	it('maps Zig token rows', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({
				items: [
					{ ...tokenWire, key: 'vip-token' },
					{ ...tokenWire, key: 'unknown-token' },
				],
			}),
		)

		const result = await listTokens()

		expect(result.map((token) => token.key)).toEqual(['vip-token', 'unknown-token'])
	})
})

describe('token regeneration', () => {
	it('returns the new plaintext and rotated token from Zig {plaintext,token}', async () => {
		fetchMock.mockResolvedValueOnce(
			jsonResponse({
				plaintext: 'sk-fake-rotated',
				token: {
					...tokenWire,
					key_preview: 'sk-new****tail',
				},
			}),
		)

		const result = await regenerateToken(tokenKey)

		expect(request(0)).toMatchObject({
			path: `/api/token/${tokenKey}/key`,
			init: { method: 'POST' },
		})
		expect(request(0).init?.body).toBeUndefined()
		expect(result).toEqual({
			plaintext: 'sk-fake-rotated',
			token: { ...tokenDto, key_preview: 'sk-new****tail' },
		})
		expect(result).not.toHaveProperty('key')
	})

	it('rejects a legacy/malformed rotation response instead of losing the new key', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ key: 'old-locator-field' }))
		await expect(regenerateToken(tokenKey)).rejects.toMatchObject({
			kind: 'decode',
		})
	})

	it('surfaces a rejected rotation', async () => {
		fetchMock.mockResolvedValueOnce(jsonResponse({ message: 'not found' }, 404))
		await expect(regenerateToken(tokenKey)).rejects.toMatchObject({
			status: 404,
		})
	})
})
