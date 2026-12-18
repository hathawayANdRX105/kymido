// 设置端点 —— 用户资料与自由格式的设置 JSON。
//
// GET/PUT /api/user/self（资料：显示名 + 修改密码）与
// GET/PUT /api/user/self/setting（偏好设置 JSON 块）。

import { api } from './client.js'

export interface UserDto {
	key: string
	username: string
	display_name: string
	email: string
	quota: number
	used_quota: number
	role: number
	status: number
	auth_version: number
	created_at: string
}

export interface UpdateSelfRequest {
	display_name?: string
	original_password?: string
	new_password?: string
}

/** GET /api/user/self/setting 返回的自由格式设置 JSON 对象。 */
export type SettingsJson = Record<string, unknown>

/** GET /api/user/self —— 当前已登录用户的资料。 */
export async function fetchSelf(): Promise<UserDto> {
	return api.get<UserDto>('/api/user/self')
}

/** 校验一次凭据代际，但不为未接受的资料开放受保护操作。 */
export async function fetchSelfForSession(credentialCheckpoint: string): Promise<UserDto> {
	return api.getSessionProfile<UserDto>(credentialCheckpoint)
}

/**
 * PUT /api/user/self —— 修改显示名和/或密码。
 *
 * 修改密码需成对提供 original_password + new_password；
 * 未传的字段由后端视为保持不变。
 */
export async function updateSelf(body: UpdateSelfRequest): Promise<UserDto> {
	return api.put<UserDto>('/api/user/self', body)
}

/** GET /api/user/self/setting —— 自由格式的设置 JSON 对象。 */
export async function fetchSettings(): Promise<SettingsJson> {
	return api.get<SettingsJson>('/api/user/self/setting')
}

/**
 * PUT /api/user/self/setting —— 合并保存用户设置。
 *
 * 只发送发生变化的值；后端会深度合并进存储的
 * JSON，并回显完整对象。
 */
export async function updateSettings(settings: SettingsJson): Promise<SettingsJson> {
	return api.put<SettingsJson>('/api/user/self/setting', settings)
}
