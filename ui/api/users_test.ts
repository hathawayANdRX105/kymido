import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'
import { listUsers, createUser, manageUser, type AdminUserDto } from '$api'
import accountWire from '../../tests/fixtures/account-wire.json'

const originalFetch = globalThis.fetch
let fetchMock: Mock

beforeEach(() => {
	fetchMock = vi.fn()
	globalThis.fetch = fetchMock as unknown as typeof globalThis.fetch
})

afterEach(() => {
	globalThis.fetch = originalFetch
	vi.restoreAllMocks()
})

function jsonResponse(body: unknown): Response {
	return new Response(JSON.stringify(body), {
		status: 200,
		headers: { 'content-type': 'application/json' },
	})
}

describe('用户传输层', () => {
	// Purpose：listUsers 必须请求带分页的用户端点，并把
	// ItemsDto 信封映射成扁平的 AdminUserDto 数组。
	// Scenario：后端对 page 1 size 100 返回 { items: [...], total }。
	// Acceptance：fetch 以 /api/user/users?page=1&size=100 调用，
	// 且函数解析为 items 数组。
	it('listUsers 请求 page 1 size 100 并返回 items', async () => {
		const items: AdminUserDto[] = [
			{
				key: 'u1',
				username: 'alice',
				display_name: 'Alice',
				email: 'alice@example.com',
				quota: 500_000,
				used_quota: 100_000,
				auth_version: 0,
				status: 1,
				role: 1,
				created_at: '2026-01-01',
			},
		]
		fetchMock.mockResolvedValue(jsonResponse({ items, total: 1 }))

		const result = await listUsers(null, 1, 100)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/user/users?page=1&size=100')
		expect(result).toEqual(items)
	})

	// Purpose：listUsers 在未给出 query 时必须省略 search 参数。
	// Scenario：search 为 null，page 与 size 都省略。
	// Acceptance：fetch URL 恰为 /api/user/users，不带查询字符串。
	it('listUsers 在未提供时不带 search/page/size', async () => {
		fetchMock.mockResolvedValue(jsonResponse({ items: [], total: 0 }))

		await listUsers(null, null, null)

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/user/users')
	})

	// Purpose：createUser 必须把创建请求 POST 到用户端点。
	// Scenario：提供了一个 CreateUserRequest 请求体。
	// Acceptance：fetch 以 POST /api/user/users 调用，且请求体
	// 以 application/json 做 JSON 序列化。
	it('createUser POST 创建请求体到 /api/user/users', async () => {
		fetchMock.mockResolvedValue(jsonResponse({ key: 'u-new' }))

		await createUser({ username: 'bob', password: 'secret', email: 'bob@example.com' })

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/user/users')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual({
			username: 'bob',
			password: 'secret',
			email: 'bob@example.com',
		})
	})

	// Purpose：凭据字节归属于后端，而不是传输层的归一化。
	// Scenario：创建时合成密码包含前导/尾随空格、一个制表符与一个换行符。
	// Acceptance：序列化后的请求保留精确密码。
	it('保留创建请求的原始凭据', async () => {
		fetchMock.mockResolvedValue(jsonResponse(accountWire.userView))
		const password = '  fake-password\t\n '

		await createUser({
			username: 'exact-user',
			password,
			email: 'exact-user@example.test',
		})

		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/user/users')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual({
			username: 'exact-user',
			password: '  fake-password\t\n ',
			email: 'exact-user@example.test',
		})
	})

	// Purpose：manageUser 必须把一个操作 POST 到管理端点。
	// Scenario：对一个已有用户键执行 disable 操作。
	// Acceptance：fetch 以 POST /api/user/users/manage 调用，并带上
	// 管理请求体。
	it('manageUser POST 操作到 /api/user/users/manage', async () => {
		fetchMock.mockResolvedValue(jsonResponse({}))

		await manageUser({ key: 'u1', action: 'disable', value: undefined })

		expect(fetchMock).toHaveBeenCalledTimes(1)
		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/user/users/manage')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual({ key: 'u1', action: 'disable' })
	})

	// Purpose：管理必须沿用既有的 action 与 AuthService 的字符串取值编码。
	// Scenario：一次角色替换收到独立提供的 UserView 响应。
	// Acceptance：真实适配器发送字符串 value，并返回线协议行。
	it('发送 set_role 值并返回权威用户', async () => {
		const updated = {
			...accountWire.userView,
			role: 10,
		}
		fetchMock.mockResolvedValue(jsonResponse(updated))

		const result = await manageUser({
			key: accountWire.userView.key,
			action: 'set_role',
			value: '10',
		})

		const [url, init] = fetchMock.mock.calls[0]
		expect(String(url)).toBe('/api/user/users/manage')
		expect(init.method).toBe('POST')
		expect(JSON.parse(String(init.body))).toEqual({
			key: accountWire.userView.key,
			action: 'set_role',
			value: '10',
		})
		expect(result).toEqual(updated)
	})

	// Purpose：失败的管理操作必须让页面的回调链拒绝。
	// Scenario：后端拒绝请求的角色替换。
	// Acceptance：真实适配器带后端消息拒绝，而不是返回成功的无操作。
	it('向上传播管理操作被拒绝', async () => {
		fetchMock.mockResolvedValue(
			new Response(JSON.stringify({ message: 'role change denied' }), { status: 400 }),
		)

		await expect(
			manageUser({ key: accountWire.userView.key, action: 'set_role', value: '10' }),
		).rejects.toThrow('role change denied')
	})

	// Purpose：非 ok 响应必须以 ApiError 的形式暴露。
	// Scenario：后端返回 500。
	// Acceptance：listUsers 拒绝。
	it('非 ok 响应时 reject', async () => {
		fetchMock.mockResolvedValue(
			new Response(JSON.stringify({ code: 500, message: 'boom' }), { status: 500 }),
		)

		await expect(listUsers(null, 1, 100)).rejects.toThrow()
	})
})
