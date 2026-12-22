// 模型菜单与配置面板共享的状态：目录来自公开模型表（/api/models），选择只留在本地。
import { channelModelAlias, listAliases, listChannels, type ChannelDto, type ModelAliasDto } from '$api'
import type { HarnessChannelView, HarnessModelView, HarnessSelection, ThinkingLevel } from '$api'
import { DEFAULT_THINKING, effectiveThinking, modelConfigFields } from './view_model.js'

const selectionStorageKey = 'kymido.harness.model-selection'
// 存储版本：v1 的 thinking 是旧默认值 off（当时没有可用的思考程度控件）；
// 升级到 v2 后保留渠道/模型选择，thinking 重置为新默认 max。
const selectionStorageVersion = 2

const knownThinkingLevels: ThinkingLevel[] = [
	'off',
	'low',
	'medium',
	'high',
	'xhigh',
	'max',
	'ultra',
]

function isThinkingLevel(value: unknown): value is ThinkingLevel {
	return typeof value === 'string' && (knownThinkingLevels as string[]).includes(value)
}

function readStoredSelection(): HarnessSelection {
	try {
		const raw = localStorage.getItem(selectionStorageKey)
		if (!raw) return { channel_key: '', model: '', thinking: DEFAULT_THINKING }
		const parsed = JSON.parse(raw) as Partial<HarnessSelection> & { version?: unknown }
		return {
			channel_key: typeof parsed.channel_key === 'string' ? parsed.channel_key : '',
			model: typeof parsed.model === 'string' ? parsed.model : '',
			thinking:
				parsed.version === selectionStorageVersion && isThinkingLevel(parsed.thinking)
					? parsed.thinking
					: DEFAULT_THINKING,
		}
	} catch {
		return { channel_key: '', model: '', thinking: DEFAULT_THINKING }
	}
}

function storeSelection(selection: HarnessSelection): void {
	try {
		localStorage.setItem(
			selectionStorageKey,
			JSON.stringify({ ...selection, version: selectionStorageVersion }),
		)
	} catch {
		// 无 localStorage（测试/隐私模式）时选择只留在内存。
	}
}

/** 模型支持的思考档位；别名没有单独列出时为空，UI 允许全部可选档位（默认 max）。 */
function effortsOf(alias: ModelAliasDto): ThinkingLevel[] {
	const capabilities = alias.capabilities
	if (!Array.isArray(capabilities)) return []
	return capabilities.filter(isThinkingLevel)
}

/** 模型窗口：公开模型列优先，其次取路由层里最大的窗口。 */
function contextWindowOf(alias: ModelAliasDto): number {
	if (alias.context_window && alias.context_window > 0) return alias.context_window
	let window = 0
	for (const tier of alias.routing?.tiers ?? []) {
		if (tier.context_window > window) window = tier.context_window
	}
	return window
}

function channelsFromAliases(aliases: ModelAliasDto[], configuredChannels: ChannelDto[]): HarnessChannelView[] {
	const channelNameByKey = new Map<string, string>()
	const channelNameByAlias = new Map<string, string>()
	for (const channel of configuredChannels) {
		channelNameByKey.set(channel.key, channel.name)
		for (const entry of channel.models ?? []) {
			const aliasName = channelModelAlias(entry)
			if (aliasName && !channelNameByAlias.has(aliasName)) channelNameByAlias.set(aliasName, channel.name)
		}
	}
	const groups = new Map<string, HarnessChannelView>()
	for (const alias of aliases) {
		const key = alias.owner || 'local'
		let channel = groups.get(key)
		if (!channel) {
			channel = {
				key,
				name: key,
				icon: alias.llm_icon ?? '',
				channel_type: 'openai',
				base_url: alias.base_url,
				models: [],
				key_count: alias.masked_key ? 1 : 0,
				headers: null,
			}
			groups.set(key, channel)
		}
		const routedName = alias.routing?.tiers
			.flatMap((tier) => tier.routes)
			.map((entry) => channelNameByKey.get(entry.channel_key))
			.find((name): name is string => Boolean(name))
		const resolvedChannelName = routedName ?? channelNameByAlias.get(alias.name)
		const model: HarnessModelView = {
			model: alias.name,
			alias: alias.name,
			context_window: contextWindowOf(alias),
			output_max: alias.max_tokens,
			efforts: effortsOf(alias),
			supports_text: true,
			supports_vision: alias.is_vision,
			configured: true,
			base_url: alias.base_url,
			source_key: alias.key,
			channel_name: resolvedChannelName,
		}
		channel.models.push(model)
	}
	return [...groups.values()]
}

export class HarnessModelState {
	channels = $state<HarnessChannelView[]>([])
	/** `/api/channel` 的真实渠道；模型菜单的「渠道」tab 用。 */
	configuredChannels = $state.raw<ChannelDto[]>([])
	selected = $state<HarnessSelection>(readStoredSelection())
	loading = $state(false)
	error = $state<string | null>(null)
	loaded = $state(false)

	/** 当前选中的渠道与模型；没有显式选择时回落到第一个可用模型。 */
	current = $derived.by((): { channel: HarnessChannelView; model: HarnessModelView } | null => {
		for (const channel of this.channels) {
			for (const model of channel.models) {
				if (channel.key === this.selected.channel_key && model.model === this.selected.model) {
					return { channel, model }
				}
			}
		}
		if (this.selected.channel_key === '' && this.selected.model === '') {
			for (const channel of this.channels) {
				if (channel.models.length > 0) return { channel, model: channel.models[0] }
			}
			return null
		}
		// 渠道内部模型：按渠道 key + 模型名从真实渠道列表里解析。
		for (const channel of this.configuredChannels) {
			if (channel.key !== this.selected.channel_key) continue
			for (const entry of channel.models ?? []) {
				const name = channelModelAlias(entry)
				if (name !== this.selected.model) continue
				return {
					channel: {
						key: channel.key,
						name: channel.name,
						icon: '',
						channel_type: channel.channel_type,
						base_url: channel.base_url,
						models: [],
						key_count: channel.key_count,
						headers: null,
					},
					model: {
						model: name,
						alias: name,
						...modelConfigFields(entry),
						supports_text: true,
						configured: false,
						base_url: channel.base_url,
						source_key: channel.key,
						channel_name: channel.name,
					},
				}
			}
		}
		return null
	})

	async ensureLoaded(): Promise<void> {
		if (this.loaded || this.loading) return
		await this.refresh()
	}

	async refresh(): Promise<void> {
		this.loading = true
		this.error = null
		try {
			// 渠道列表单独失败时只影响「渠道」tab，不拖垮模型目录。
			const [aliases, configuredChannels] = await Promise.all([
				listAliases(),
				listChannels().catch(() => [] as ChannelDto[]),
			])
			this.channels = channelsFromAliases(aliases, configuredChannels)
			this.configuredChannels = configuredChannels
			const current = this.current
			if (current) {
				this.selected = {
					...this.selected,
					thinking: effectiveThinking(current.model.efforts, this.selected.thinking),
				}
			} else {
				const first = this.channels.find((channel) => channel.models.length > 0)
				this.selected = first
					? {
							channel_key: first.key,
							model: first.models[0].model,
							thinking: effectiveThinking(first.models[0].efforts, this.selected.thinking),
						}
					: { channel_key: '', model: '', thinking: DEFAULT_THINKING }
			}
			storeSelection(this.selected)
			this.loaded = true
		} catch (error) {
			this.error = error instanceof Error ? error.message : String(error)
		} finally {
			this.loading = false
		}
	}

	/** 选择只写本地，请求时随 prompt 带给 harness。 */
	select(channelKey: string, model: string, thinking: ThinkingLevel): void {
		this.selected = { channel_key: channelKey, model, thinking }
		storeSelection(this.selected)
	}
}

export const harnessModelState = new HarnessModelState()
