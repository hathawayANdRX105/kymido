// 认证线协议适配器。令牌持久化属于认证会话
// 所有者，且发生在它接受一个仍属于活动请求的响应之后。
import { api, ApiError } from './client.js'
import { t } from '$i18n/index.svelte.js'
import type { UserDto } from './settings.js'

export interface LoginRequest {
	email: string
	password: string
}

export interface SendVerificationCodeRequest {
	email: string
	locale?: string
}

export interface RegisterRequest {
	username: string
	email: string
	password: string
	code: string
	invite?: string
}
export interface LoginResponse {
	user: UserDto
	access_token: string
	refresh_token: string
	expires_in: number
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return value !== null && typeof value === 'object' && !Array.isArray(value)
}

/** 在把会话视为已认证之前，先校验当前账户的线协议形状。 */
export function decodeUserProfile(value: unknown): UserDto {
	const strings = ['key', 'username', 'display_name', 'email', 'created_at']
	const numbers = ['role', 'status', 'quota', 'used_quota', 'auth_version']
	if (
		!isRecord(value) ||
		!strings.every((key) => typeof value[key] === 'string') ||
		!numbers.every((key) => typeof value[key] === 'number' && Number.isFinite(value[key])) ||
		!value.key ||
		!Number.isInteger(value.role) ||
		!Number.isInteger(value.status)
	) {
		throw new ApiError('decode', t('relay.api.decode_failed'))
	}
	return value as unknown as UserDto
}

/** POST /api/user/login —— 匿名凭据，返回已校验的会话负载。 */
export async function login(request: LoginRequest): Promise<LoginResponse> {
	const value = await api.postPublic<unknown>('/api/user/login', {
		email: request.email,
		password: request.password,
	})
	if (
		!isRecord(value) ||
		typeof value.access_token !== 'string' ||
		!value.access_token ||
		typeof value.refresh_token !== 'string' ||
		!value.refresh_token ||
		typeof value.expires_in !== 'number' ||
		!Number.isFinite(value.expires_in)
	) {
		throw new ApiError('decode', t('relay.api.decode_failed'))
	}
	return {
		user: decodeUserProfile(value.user),
		access_token: value.access_token,
		refresh_token: value.refresh_token,
		expires_in: value.expires_in,
	}
}

/** POST /api/user/send-code —— 发送注册邮箱验证码（6 位数字，返回 204）。 */
export async function sendVerificationCode(request: SendVerificationCodeRequest): Promise<void> {
	await api.postPublic('/api/user/send-code', request)
}

/** POST /api/user/register —— 校验验证码并注册用户（返回 UserDto，而非登录令牌）。 */
export async function register(request: RegisterRequest): Promise<UserDto> {
	return decodeUserProfile(await api.postPublic<unknown>('/api/user/register', request))
}
/** POST /api/user/logout —— 本地登出后吊销捕获的 refresh 令牌。 */
export async function revokeSession(refreshToken: string): Promise<void> {
	await api.postPublic('/api/user/logout', { refresh_token: refreshToken })
}

/** 对现有后端角色边界的 UI 投影；授权仍由服务端掌握。 */
export function isAdminRole(role: number): boolean {
	return role >= 10
}
