// 通用预设端点 —— /api/presets CRUD，按 kind 归类，format 指明负载形态。

import { api, ApiError } from './client.js'
import { listAllPages } from './pagination.js'
import { t } from '$i18n/index.svelte.js'

export type PresetFormat = 'text' | 'headers' | 'json' | 'options'

export interface PresetDto {
	key: string
	kind: string
	name: string
	body: string
	format: PresetFormat
	created_at: string
	updated_at: string
}

export interface PresetCreateRequest {
	kind: string
	name: string
	body?: string
	format?: PresetFormat
}

export interface PresetUpdateRequest {
	name?: string
	body?: string
	format?: PresetFormat
}

function asFormat(value: unknown): PresetFormat {
	if (value === 'headers' || value === 'json' || value === 'options') return value
	return 'text'
}

function presetFromWire(raw: unknown): PresetDto {
	if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
		throw new ApiError('decode', t('relay.api.decode_failed'))
	}
	const row = raw as Record<string, unknown>
	return {
		key: typeof row.key === 'string' ? row.key : '',
		kind: typeof row.kind === 'string' ? row.kind : '',
		name: typeof row.name === 'string' ? row.name : '',
		body: typeof row.body === 'string' ? row.body : '',
		format: asFormat(row.format),
		created_at: typeof row.created_at === 'string' ? row.created_at : '',
		updated_at: typeof row.updated_at === 'string' ? row.updated_at : '',
	}
}

/** GET /api/presets —— 全部预设；传 kind 时按种类过滤。 */
export async function listPresets(kind?: string): Promise<PresetDto[]> {
	const path = kind ? `/api/presets?kind=${encodeURIComponent(kind)}` : '/api/presets'
	return (await listAllPages<unknown>(path)).map(presetFromWire)
}

export async function createPreset(body: PresetCreateRequest): Promise<PresetDto> {
	return presetFromWire(await api.post<unknown>('/api/presets', body))
}

export async function updatePreset(key: string, body: PresetUpdateRequest): Promise<PresetDto> {
	return presetFromWire(await api.put<unknown>(`/api/presets/${encodeURIComponent(key)}`, body))
}

export function deletePreset(key: string): Promise<void> {
	return api.delete<void>(`/api/presets/${encodeURIComponent(key)}`)
}

// 请求头预设：种类 channels.headers，body 存 JSON 对象文本。
export interface HeaderPresetDto {
	key: string
	name: string
	headers: string
}

export async function listHeaderPresets(): Promise<HeaderPresetDto[]> {
	return (await listPresets('channels.headers')).map((row) => ({
		key: row.key,
		name: row.name,
		headers: row.body,
	}))
}

export function createHeaderPreset(
	name: string,
	headers: Record<string, string>,
): Promise<PresetDto> {
	return createPreset({
		kind: 'channels.headers',
		name,
		body: JSON.stringify(headers),
		format: 'headers',
	})
}
