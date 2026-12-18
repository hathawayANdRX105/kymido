// Kymido 线上协议适配层。Zig 服务只保存了 Ferrite
// 控制台字段的一个较小子集；这些辅助函数把它的响应投影为
// UI 的 DTO，并把 UI 的请求体转换回 Zig DTO 接受的字段。

import { ApiError } from './client.js'
import type { ModelAliasDto } from './aliases.js'
import type { TokenDto } from './tokens.js'
import type { SystemInfoView } from './system.js'

export type Wire = Record<string, unknown>

const text = (value: unknown, fallback = ''): string =>
	typeof value === 'string' ? value : fallback

const number = (value: unknown, fallback = 0): number =>
	typeof value === 'number' && Number.isFinite(value) ? value : fallback

const boolean = (value: unknown): boolean => value === true || value === 1 || value === '1'

const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : [])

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

export function tokenFromWire(raw: Wire): TokenDto {
	return {
		key: text(raw.key),
		user_key: text(raw.user_key),
		name: text(raw.name),
		key_preview: text(raw.key_preview),
		quota: number(raw.quota),
		unlimited_quota: boolean(raw.unlimited_quota),
		used_quota: number(raw.used_quota),
		expires_at: raw.expires_at == null ? null : text(raw.expires_at),
		status: number(raw.status, 1),
		created_at: text(raw.created_at),
	}
}

export function tokenRequestToWire(body: object): Record<string, unknown> {
	const input = body as Record<string, unknown>
	const result: Record<string, unknown> = {}
	if (typeof input.name === 'string') result.name = input.name
	if (typeof input.quota === 'number') {
		if (!Number.isSafeInteger(input.quota) || input.quota < 0) {
			throw new ApiError('http', 'Token quota must be a non-negative safe integer.', 422)
		}
		result.quota = input.quota
	}
	if (input.unlimited_quota !== undefined && typeof input.unlimited_quota !== 'boolean') {
		throw new ApiError('http', 'Token unlimited_quota must be a JSON boolean.', 422)
	}
	if (input.unlimited_quota === true) {
		if (result.quota !== undefined && result.quota !== 0) {
			throw new ApiError('http', 'An unlimited token must have zero quota.', 422)
		}
		result.quota = 0
	}
	if (typeof input.unlimited_quota === 'boolean') {
		result.unlimited_quota = input.unlimited_quota
	}
	if (typeof input.status === 'number') {
		// 控制台把禁用写成 2；Zig 的令牌服务存的是 0/1。
		if (input.status === 2) {
			result.status = 0
		} else if (input.status === 0 || input.status === 1) {
			result.status = input.status
		} else {
			throw new ApiError('http', 'Token status must be 1 (enabled) or 2 (disabled).', 422)
		}
	}
	if (input.expires_at !== undefined) result.expires_at = input.expires_at
	return result
}

export function systemFromWire(raw: Wire): SystemInfoView {
	const nested = (name: string): Wire => (raw[name] as Wire | undefined) ?? {}
	const runtime = nested('runtime')
	const uptime = nested('uptime')
	const memory = nested('memory')
	const cpu = nested('cpu')
	const database = nested('database')
	const counts = nested('counts')
	const pick = (a: unknown, b: unknown, fallback = 0): number =>
		number(b === undefined ? a : b, fallback)
	return {
		runtime: {
			version: text(runtime.version) || text(raw.version, '0.1.0'),
			os: text(runtime.os) || text(raw.os, '-'),
			arch: text(runtime.arch) || text(raw.arch, '-'),
			hostname: text(runtime.hostname) || text(raw.hostname, '-'),
		},
		uptime: {
			started_at: text(uptime.started_at) || text(raw.started_at),
			uptime_seconds: pick(raw.uptime_seconds, uptime.uptime_seconds),
		},
		memory: {
			process_rss_bytes: pick(raw.process_rss_bytes, memory.process_rss_bytes),
			process_virt_bytes: pick(raw.process_virt_bytes, memory.process_virt_bytes),
			system_total_bytes: pick(raw.system_total_bytes, memory.system_total_bytes),
			system_used_bytes: pick(raw.system_used_bytes, memory.system_used_bytes),
			system_available_bytes: pick(raw.system_available_bytes, memory.system_available_bytes),
		},
		cpu: {
			num_cpus: pick(raw.num_cpus, cpu.num_cpus),
			load_avg_1m: typeof cpu.load_avg_1m === 'number' ? cpu.load_avg_1m : null,
			load_avg_5m: typeof cpu.load_avg_5m === 'number' ? cpu.load_avg_5m : null,
			load_avg_15m: typeof cpu.load_avg_15m === 'number' ? cpu.load_avg_15m : null,
		},
		database: {
			status: text(database.status) || text(raw.engine, 'connected'),
			pool_size: pick(raw.pool_size, database.pool_size),
			idle_connections: pick(raw.idle_connections, database.idle_connections),
		},
		counts: {
			users: pick(raw.user_count, counts.users),
			channels: pick(raw.channel_count, counts.channels),
			active_channels: pick(
				raw.active_channel_count,
				counts.active_channels,
				pick(undefined, raw.channel_count),
			),
			models: pick(raw.model_count, counts.models),
			tokens: pick(raw.token_count, counts.tokens),
		},
	}
}

export function gatewayHealthFromWire(raw: unknown): { items: Wire[] } {
	if (Array.isArray(raw)) return { items: raw as Wire[] }
	const item = raw as Wire | null
	return { items: list(item?.items) as Wire[] }
}
