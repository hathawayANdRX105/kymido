// 用户端点 —— 管理员用户列表、创建与管理操作。
//
// GET /api/user/users 支持 search/page/size，返回 ItemsDto<AdminUserDto>。
// POST /api/user/users 创建用户；POST /api/user/users/manage 执行
// 管理动作（enable/disable/set_role/adjust_quota/reset_password）。

import { api, ApiError } from './client.js'
import { localCollection, onMissingRoute } from './local_data.js'

/** 后端返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** GET /api/user/users —— 一位管理员用户行。 */
export interface AdminUserDto {
	key: string
	username: string
	display_name: string
	email: string
	quota: number
	used_quota: number
	auth_version: number
	status: number
	role: number
	created_at: string
}

/** POST /api/user/users —— 创建管理员用户。 */
export interface CreateUserRequest {
	username: string
	password: string
	email?: string
	role?: number
	quota?: number
}

/** app-dto 的 `ManageUserAction` 枚举既有线取值。 */
export type ManageUserAction =
	| 'enable'
	| 'disable'
	| 'set_role'
	| 'adjust_quota'
	| 'reset_password'

/** POST /api/user/users/manage —— 管理操作。 */
export interface ManageUserRequest {
	key: string
	action: ManageUserAction
	value?: string
}

const localUsers = localCollection<AdminUserDto>('admin-users', () =>
	['admin_dev', 'demo_user', 'alice', 'bob'].map((name, index) => ({
		key: `local-user-${index + 1}`,
		username: name,
		display_name: name,
		email: `${name}@example.com`,
		quota: 5000000,
		used_quota: index * 120000,
		auth_version: 2,
		status: 1,
		role: index === 0 ? 100 : 1,
		created_at: '2026-11-20T00:00:00Z',
	})),
)

export async function listUsers(
	search: string | null,
	page: number | null,
	size: number | null,
): Promise<AdminUserDto[]> {
	const params = new URLSearchParams()
	if (search) params.set('search', search)
	if (page != null) params.set('page', String(page))
	if (size != null) params.set('size', String(size))
	const qs = params.toString()
	const path = qs ? `/api/user/users?${qs}` : '/api/user/users'
	return onMissingRoute(
		api.get<ItemsDto<AdminUserDto>>(path).then((dto) => dto.items ?? []),
		() => {
			const query = search?.trim().toLocaleLowerCase() ?? ''
			let rows = localUsers
				.all()
				.filter(
					(row) =>
						!query ||
						[row.username, row.email, row.display_name].some((value) =>
							value.toLocaleLowerCase().includes(query),
						),
				)
			if (page != null || size != null) {
				const pageNo = Number.isFinite(page) && (page ?? 1) > 0 ? Math.trunc(page ?? 1) : 1
				const pageSize = Number.isFinite(size)
					? Math.min(Math.max(Math.trunc(size ?? 100), 1), 100)
					: 100
				rows = rows.slice((pageNo - 1) * pageSize, pageNo * pageSize)
			}
			return rows
		},
	)
}

export function createUser(body: CreateUserRequest): Promise<unknown> {
	return onMissingRoute(api.post('/api/user/users', body), () => {
		const username = body.username.trim()
		if (!username || !body.password) {
			throw new ApiError('http', 'A username and password are required.', 422)
		}
		if (localUsers.all().some((user) => user.username === username)) {
			throw new ApiError('http', `Username "${username}" is already taken.`, 409)
		}
		// 本地没有认证端点，凭据也不能被当成一次模拟登录来存储。
		// 直接拒绝，而不是创建一个无法使用的账户。
		throw new ApiError(
			'http',
			'Local account creation is unavailable: local users cannot authenticate. Use registration or a backend with user management.',
			501,
		)
	})
}

function integerValue(value: string | undefined, label: string, minimum = 0): number {
	const parsed = Number(value ?? '')
	if (!value || !Number.isSafeInteger(parsed) || parsed < minimum) {
		throw new ApiError(
			'http',
			`${label} must be an integer greater than or equal to ${minimum}.`,
			422,
		)
	}
	return parsed
}

export function manageUser(body: ManageUserRequest): Promise<AdminUserDto> {
	return onMissingRoute(api.post<AdminUserDto>('/api/user/users/manage', body), () => {
		const row = localUsers.all().find((user) => user.key === body.key)
		if (!row) throw new ApiError('http', 'User not found.', 404)
		const next: AdminUserDto = { ...row }
		switch (body.action) {
			case 'enable':
				next.status = 1
				break
			case 'disable':
				next.status = 2
				break
			case 'set_role':
				next.role = integerValue(body.value, 'Role')
				break
			case 'adjust_quota':
				next.quota = integerValue(body.value, 'Quota')
				break
			case 'reset_password':
				throw new ApiError(
					'http',
					'Local password reset is unavailable: local users cannot authenticate.',
					501,
				)
		}
		return localUsers.upsert(next)
	})
}
