// 别名端点 — /api/models 行（网关对外的公开模型名）。

import { api } from './client.js'
import { aliasCreateToWire, aliasFromWire, aliasUpdateToWire, type Wire } from './kymido_compat.js'
import { listAllPages } from './pagination.js'

export type AliasLayerStrategy = 'priority' | 'context'
export type AliasRouteSelector = 'p2c' | 'weighted_random' | 'round_robin' | 'sequential'

export interface AliasRoute {
	channel_key: string
	upstream_model: string
	weight: number
}

export interface AliasRouteTier {
	id: string
	priority: number
	context_window: number
	selector: AliasRouteSelector
	routes: AliasRoute[]
}

export interface AliasRouting {
	strategy: AliasLayerStrategy
	tiers: AliasRouteTier[]
}

/** 后端返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** GET /api/models — 一行别名。 */
export interface ModelAliasDto {
	key: string
	name: string
	description?: string
	owner: string
	model_type: string
	base_url: string
	llm_icon: string | null
	/** Zig 别名行的上游模型 id；与 provider 的 base URL 不同。 */
	upstream?: string
	masked_key: string
	capabilities: unknown
	speed: number
	rating: unknown
	usage_count: number
	max_tokens: number
	is_vision: boolean
	is_tool: boolean
	status: number
	input_per_1k: number
	output_per_1k: number
	multiplier: number
	context_window: number | null
	routing?: AliasRouting | null
	created_at: string
	updated_at: string
}

export interface AliasUpdateRequest {
	name?: string
	description?: string
	owner?: string
	api_key?: string
	model_type?: string
	base_url?: string
	llm_icon?: string | null
	capabilities?: unknown
	speed?: number
	rating?: unknown
	max_tokens?: number
	is_vision?: boolean
	is_tool?: boolean
	input_per_1k?: number
	output_per_1k?: number
	multiplier?: number
	context_window?: number | null
	status?: number
	upstream?: string
	routing?: AliasRouting
}

/** POST /api/models — 必填字段加上后端需要的 jsonb 负载。 */
export interface AliasCreateRequest {
	name: string
	description?: string
	/** Zig 接受的上游模型 id；与 provider 的 base URL 不同。 */
	upstream?: string
	owner?: string
	api_key?: string
	model_type?: string
	base_url?: string
	capabilities?: unknown
	speed?: number
	rating?: unknown
	llm_icon?: string | null
	max_tokens?: number
	is_vision?: boolean
	is_tool?: boolean
	input_per_1k?: number
	output_per_1k?: number
	multiplier?: number
	context_window?: number | null
	status?: number
	routing?: AliasRouting
}

export async function listAliases(): Promise<ModelAliasDto[]> {
	return (await listAllPages<Wire>('/api/models')).map(aliasFromWire)
}

export async function createAlias(body: AliasCreateRequest): Promise<ModelAliasDto> {
	return aliasFromWire(await api.post<Wire>('/api/models', aliasCreateToWire(body)))
}

export function deleteAlias(key: string): Promise<void> {
	return api.delete<void>(`/api/models/${key}`)
}

export async function updateAlias(key: string, body: AliasUpdateRequest): Promise<ModelAliasDto> {
	return aliasFromWire(await api.put<Wire>(`/api/models/${key}`, aliasUpdateToWire(body)))
}
