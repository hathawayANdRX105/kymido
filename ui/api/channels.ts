// 渠道端点——上游渠道及其凭据/模型映射。

import { api, ApiError } from './client.js'
import { t } from '$i18n/index.svelte.js'

/** 后端返回的标准列表信封。 */
export interface ItemsDto<T> {
	items: T[]
	total?: number
}

/** 渠道模型条目要么是裸别名串，要么是带运行时校验字段的映射对象；映射对象可携带模型参数配置。 */
export type ChannelModel =
	| string
	| {
			alias?: unknown
			upstream?: unknown
			context_window?: unknown
			output_max?: unknown
			efforts?: unknown
			capabilities?: unknown
	  }

/** 渠道模型条目里保存的模型参数（字段缺省时不返回）。 */
export interface ChannelModelConfig {
	context_window?: number
	output_max?: number
	efforts?: string[]
	capabilities?: string[]
}

/** 两种渠道模型形状中的归一模型名。 */
export function channelModelAlias(entry: ChannelModel): string {
	if (typeof entry === 'string') return entry
	if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return ''
	return typeof entry.alias === 'string' ? entry.alias : ''
}

/** 渠道映射别名时的上游模型 id；未映射时为空。 */
export function channelModelUpstream(entry: ChannelModel): string {
	if (typeof entry === 'string' || !entry || typeof entry !== 'object' || Array.isArray(entry))
		return ''
	return typeof entry.upstream === 'string' ? entry.upstream : ''
}

/** 读取渠道模型条目上保存的模型参数（上下文 / 输出 / 推理强度 / 输入类型）。 */
export function channelModelConfig(entry: ChannelModel): ChannelModelConfig {
	if (typeof entry === 'string' || !entry || typeof entry !== 'object' || Array.isArray(entry)) return {}
	const config: ChannelModelConfig = {}
	if (typeof entry.context_window === 'number' && Number.isFinite(entry.context_window) && entry.context_window >= 0) {
		config.context_window = entry.context_window
	}
	if (typeof entry.output_max === 'number' && Number.isFinite(entry.output_max) && entry.output_max >= 0) {
		config.output_max = entry.output_max
	}
	if (Array.isArray(entry.efforts)) {
		config.efforts = entry.efforts.filter((item): item is string => typeof item === 'string')
	}
	if (Array.isArray(entry.capabilities)) {
		config.capabilities = entry.capabilities.filter((item): item is string => typeof item === 'string')
	}
	return config
}

/** GET /api/channel——单个上游渠道。列表路由上 `keys` 被掩码或为 null。 */
export interface ChannelDto {
	key: string
	name: string
	channel_type: string
	base_url: string
	key_count: number
	keys: string[] | null
	models: ChannelModel[] | null
	groups: string[]
	weight: number
	status: number
	tags: unknown
	settings: unknown
	test_model: string | null
	remark: string
	created_at: string
	updated_at: string
}

export interface ChannelCreateRequest {
	name: string
	channel_type?: string
	base_url: string
	keys?: string[]
	models?: unknown
	test_model?: string | null
	remark?: string
	tags?: unknown
	settings?: unknown
}

export interface ChannelUpdateRequest {
	name?: string
	channel_type?: string
	base_url?: string
	keys?: string[]
	models?: unknown
	test_model?: string | null
	remark?: string
	tags?: unknown
	settings?: unknown
}

export async function listChannels(): Promise<ChannelDto[]> {
	const page = await api.get<ItemsDto<ChannelDto>>('/api/channel?page=1&size=100')
	if (!page || !Array.isArray(page.items))
		throw new ApiError('decode', t('relay.api.decode_failed'))
	return page.items.map(checkedChannel)
}

// 写侧域校验器接受数组或 null，不接受任意 JSON
// 对象。在页面投影遍历之前校验响应容器。
function checkedChannel(channel: ChannelDto): ChannelDto {
	if (!channel || (channel.models !== null && !Array.isArray(channel.models))) {
		throw new ApiError('decode', t('relay.api.decode_failed'))
	}
	return channel
}

const CHANNEL_WRITE_FIELDS = [
	'name',
	'channel_type',
	'base_url',
	'keys',
	'models',
	'test_model',
	'remark',
	'tags',
	'settings',
] as const

function channelWriteToWire(body: object): Record<string, unknown> {
	const source = body as Record<string, unknown>
	const wire: Record<string, unknown> = {}
	for (const field of CHANNEL_WRITE_FIELDS) {
		if (source[field] !== undefined) wire[field] = source[field]
	}
	return wire
}

export async function createChannel(body: ChannelCreateRequest): Promise<ChannelDto> {
	return checkedChannel(await api.post<ChannelDto>('/api/channel', channelWriteToWire(body)))
}

export async function updateChannel(key: string, body: ChannelUpdateRequest): Promise<ChannelDto> {
	return checkedChannel(await api.put<ChannelDto>(`/api/channel/${key}`, channelWriteToWire(body)))
}

export function deleteChannel(key: string): Promise<unknown> {
	return api.delete(`/api/channel/${key}`)
}

export interface FetchChannelModelsRequest {
	channel_key?: string
	channel_type?: string
	base_url?: string
	api_key?: string
	settings?: unknown
}

export async function fetchChannelModels(body: FetchChannelModelsRequest): Promise<string[]> {
	const res = await api.post<{ models?: unknown }>('/api/channel/fetch_models', body)
	if (!res || !Array.isArray(res.models)) {
		throw new ApiError('decode', t('relay.api.decode_failed'))
	}
	return res.models.filter((item): item is string => typeof item === 'string' && item.length > 0)
}
