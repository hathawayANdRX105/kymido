// 模型菜单与配置面板共享的状态：目录来自公开模型表（/api/models）。
//
// 选择分两层：全局默认（新建会话/草稿态用，存 localStorage 单键）与
// 每个会话自己的一份（存 `kymido.harness.session-selection:<id>`）。
// 会话被首次打开时把当时的全局默认快照给自己，之后在菜单里的改动只
// 写自己那份——这就是「每个会话用它启动时的模型」，互不影响。
import { channelModelAlias, listAliases, listChannels, type ChannelDto, type ModelAliasDto } from '$api'
import type { HarnessChannelView, HarnessModelView, HarnessSelection, ThinkingLevel } from '$api'
import { DEFAULT_THINKING, effectiveThinking, modelConfigFields } from './view_model.js'

const selectionStorageKey = 'kymido.harness.model-selection'
/** 会话自己的选择按会话 id 分键存储。 */
const sessionSelectionStorageKeyPrefix = 'kymido.harness.session-selection:'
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

function emptySelection(): HarnessSelection {
	return { channel_key: '', model: '', thinking: DEFAULT_THINKING }
}

/** 解析一条已存选择；读不到/解析失败返回 null，由调用方决定回落。 */
function parseSelection(raw: string): HarnessSelection | null {
	try {
		const parsed = JSON.parse(raw) as Partial<HarnessSelection> & { version?: unknown }
		if (!parsed || typeof parsed !== 'object') return null
		return {
			channel_key: typeof parsed.channel_key === 'string' ? parsed.channel_key : '',
			model: typeof parsed.model === 'string' ? parsed.model : '',
			thinking:
				parsed.version === selectionStorageVersion && isThinkingLevel(parsed.thinking)
					? parsed.thinking
					: DEFAULT_THINKING,
		}
	} catch {
		return null
	}
}

function readStored(key: string): HarnessSelection | null {
	try {
		const raw = localStorage.getItem(key)
		return raw === null ? null : parseSelection(raw)
	} catch {
		// 无 localStorage（测试/隐私模式）时选择只留在内存。
		return null
	}
}

function storeStored(key: string, selection: HarnessSelection): void {
	try {
		localStorage.setItem(key, JSON.stringify({ ...selection, version: selectionStorageVersion }))
	} catch {
		// 无 localStorage（测试/隐私模式）时选择只留在内存。
	}
}

function removeStored(key: string): void {
	try {
		localStorage.removeItem(key)
	} catch {
		// 同上：没有存储就没有残留可清。
	}
}

function sessionSelectionKey(sessionId: string): string {
	return `${sessionSelectionStorageKeyPrefix}${sessionId}`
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
	/** 全局默认选择：新建会话与草稿态用，也是会话第一次被打开时的快照来源。 */
	selected = $state<HarnessSelection>(readStored(selectionStorageKey) ?? emptySelection())
	loading = $state(false)
	error = $state<string | null>(null)
	loaded = $state(false)
	/** 当前聊天目标会话；null 表示草稿态（跟随全局默认）。 */
	activeSessionId = $state<string | null>(null)
	/** 绑定会话自己的一份选择；null 表示该会话还没绑定过。 */
	sessionSelection = $state<HarnessSelection | null>(null)

	/** 菜单与发送真正读取的选择：绑定会话 > 全局默认。 */
	get active(): HarnessSelection {
		return this.sessionSelection ?? this.selected
	}

	/** 把一条选择解析成「渠道 + 模型」；指向已消失的模型时返回 null。 */
	resolveSelection(selection: HarnessSelection): { channel: HarnessChannelView; model: HarnessModelView } | null {
		for (const channel of this.channels) {
			for (const model of channel.models) {
				if (channel.key === selection.channel_key && model.model === selection.model) {
					return { channel, model }
				}
			}
		}
		if (selection.channel_key === '' && selection.model === '') {
			for (const channel of this.channels) {
				if (channel.models.length > 0) return { channel, model: channel.models[0] }
			}
			return null
		}
		// 渠道内部模型：按渠道 key + 模型名从真实渠道列表里解析。
		for (const channel of this.configuredChannels) {
			if (channel.key !== selection.channel_key) continue
			for (const entry of channel.models ?? []) {
				const name = channelModelAlias(entry)
				if (name !== selection.model) continue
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
	}

	/** 当前选中的渠道与模型；没有显式选择时回落到第一个可用模型。 */
	current = $derived.by(() => this.resolveSelection(this.active))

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
			// 归一化当前生效的那条选择（绑定会话时写回会话份）：失效的模型收敛到
			// 首个可用模型，thinking 收敛到模型支持的档位，与全局默认同一套规则。
			const current = this.current
			if (current) {
				this.writeSelection({
					...this.active,
					thinking: effectiveThinking(current.model.efforts, this.active.thinking),
				})
			} else {
				const first = this.channels.find((channel) => channel.models.length > 0)
				this.writeSelection(
					first
						? {
								channel_key: first.key,
								model: first.models[0].model,
								thinking: effectiveThinking(first.models[0].efforts, this.active.thinking),
							}
						: emptySelection(),
				)
			}
			this.loaded = true
		} catch (error) {
			this.error = error instanceof Error ? error.message : String(error)
		} finally {
			this.loading = false
		}
	}

	/** 选择只写本地，请求时随 prompt 带给 harness；绑定会话时写会话自己那份。 */
	select(channelKey: string, model: string, thinking: ThinkingLevel): void {
		this.writeSelection({ channel_key: channelKey, model, thinking })
	}

	/** 落到该去的地方：绑定会话时写会话份并镜像全局种子（未来新会话的启动选择）。 */
	private writeSelection(selection: HarnessSelection): void {
		this.selected = selection
		storeStored(selectionStorageKey, selection)
		const sessionId = this.activeSessionId
		if (sessionId !== null && this.sessionSelection !== null) {
			this.sessionSelection = selection
			storeStored(sessionSelectionKey(sessionId), selection)
		}
	}

	/**
	 * 绑定聊天目标会话：菜单与发送从此读该会话自己的选择。
	 * 首次绑定（会话还没有自己的选择）时把当时的全局默认快照给它——
	 * 「每个会话用它启动时选中的模型」。重复绑定同一会话是空操作。
	 */
	bindSession(sessionId: string): void {
		if (sessionId === this.activeSessionId && this.sessionSelection !== null) return
		const stored = readStored(sessionSelectionKey(sessionId))
		this.activeSessionId = sessionId
		this.sessionSelection = stored ?? { ...this.selected }
		if (!stored) storeStored(sessionSelectionKey(sessionId), this.sessionSelection)
	}

	/** 新建草稿态：跟随全局默认，不改写任何会话自己的那份。 */
	unbindSession(): void {
		this.activeSessionId = null
		this.sessionSelection = null
	}

	/** 分叉：新会话继承源会话自己的选择；源会话没绑定过时新会话继续跟随默认。 */
	forkSelection(fromId: string, toId: string): void {
		const source =
			fromId === this.activeSessionId && this.sessionSelection !== null
				? this.sessionSelection
				: readStored(sessionSelectionKey(fromId))
		if (source) storeStored(sessionSelectionKey(toId), source)
	}

	/** 会话被删除时丢弃它的选择，避免下次同 id 命中残留。 */
	dropSelection(sessionId: string): void {
		if (sessionId === this.activeSessionId) this.unbindSession()
		removeStored(sessionSelectionKey(sessionId))
	}
}

export const harnessModelState = new HarnessModelState()
