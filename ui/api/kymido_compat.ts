// Kymido 线上协议适配层。Zig 服务只保存了 Ferrite
// 控制台字段的一个较小子集；这些辅助函数把它的响应投影为
// UI 的 DTO，并把 UI 的请求体转换回 Zig DTO 接受的字段。

import { ApiError } from './client.js'
import type { ModelAliasDto } from './aliases.js'

export type Wire = Record<string, unknown>

const text = (value: unknown, fallback = ''): string =>
	typeof value === 'string' ? value : fallback

const number = (value: unknown, fallback = 0): number =>
	typeof value === 'number' && Number.isFinite(value) ? value : fallback

const boolean = (value: unknown): boolean => value === true || value === 1 || value === '1'

export function itemsFromWire(raw: unknown): Wire[] {
	if (Array.isArray(raw)) {
		if (raw.every((item) => item !== null && typeof item === 'object' && !Array.isArray(item))) {
			return raw as Wire[]
		}
	} else {
		const item = raw as Wire | null
		const items = item?.items
		if (
			Array.isArray(items) &&
			items.every((row) => row !== null && typeof row === 'object' && !Array.isArray(row))
		) {
			return items as Wire[]
		}
	}
	throw new ApiError('decode', 'List response is malformed.')
}

export function aliasFromWire(raw: Wire): ModelAliasDto {
	return {
		key: text(raw.key),
		name: text(raw.alias) || text(raw.name),
		description: text(raw.description),
		owner: text(raw.owner),
		model_type: text(raw.model_type),
		base_url: text(raw.base_url),
		upstream: text(raw.upstream),
		llm_icon: raw.llm_icon == null ? null : text(raw.llm_icon) || null,
		masked_key: text(raw.masked_key),
		capabilities: raw.capabilities ?? [],
		speed: number(raw.speed),
		rating: (raw.rating as ModelAliasDto['rating']) ?? {},
		usage_count: number(raw.usage_count),
		max_tokens: number(raw.max_tokens),
		is_vision: boolean(raw.is_vision),
		is_tool: boolean(raw.is_tool),
		status: number(raw.status, 1),
		input_per_1k: number(raw.input_per_1k),
		output_per_1k: number(raw.output_per_1k),
		multiplier: number(raw.multiplier, 1),
		context_window: raw.context_window == null ? null : number(raw.context_window),
		routing: (raw.routing as ModelAliasDto['routing']) ?? null,
		created_at: text(raw.created_at),
		updated_at: text(raw.updated_at) || text(raw.created_at),
	}
}

const ALIAS_FIELDS = [
	'name',
	'description',
	'owner',
	'api_key',
	'model_type',
	'base_url',
	'llm_icon',
	'capabilities',
	'speed',
	'rating',
	'max_tokens',
	'is_vision',
	'is_tool',
	'input_per_1k',
	'output_per_1k',
	'multiplier',
	'context_window',
	'status',
	'upstream',
	'routing',
] as const

function aliasRequestToWire(body: object, requireName: boolean): Record<string, unknown> {
	const input = body as Record<string, unknown>
	if (requireName && (typeof input.name !== 'string' || !input.name)) {
		throw new ApiError('http', 'Alias name is required.', 422)
	}
	const result: Record<string, unknown> = {}
	for (const field of ALIAS_FIELDS) {
		if (input[field] !== undefined) result[field] = input[field]
	}
	return result
}

export function aliasCreateToWire(body: object): Record<string, unknown> {
	return aliasRequestToWire(body, true)
}

export function aliasUpdateToWire(body: object): Record<string, unknown> {
	return aliasRequestToWire(body, false)
}
