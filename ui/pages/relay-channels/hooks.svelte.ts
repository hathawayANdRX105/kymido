// 渠道页面状态：渠道列表 + 每渠道探针历史 + 请求头预设 + 渠道消耗汇总。
// 探针历史为每个渠道一次请求；失败降级为“无数据”，不会把卡片清空。

import {
	createChannel,
	errorMessage,
	getChannelMonitor,
	listChannelStats,
	listAliases,
	listChannels,
	listHeaderPresets,
	probeChannelMonitor,
	probeChannelMonitorDraft,
	updateChannel,
	type ChannelCreateRequest,
	type ChannelDto,
	type ChannelMonitorDto,
	type ChannelStatDto,
	type ChannelUpdateRequest,
	type ModelAliasDto,
	type HeaderPresetDto,
	type MonitorProbeDraftRequest,
	type MonitorProbeResultDto,
} from '$api'
import { buildChannelRows, type ChannelRow } from './view_model.js'

export class ChannelsStore {
	channels = $state.raw<ChannelDto[]>([])
	aliases = $state.raw<ModelAliasDto[] | null>(null)
	monitors = $state.raw<Record<string, ChannelMonitorDto>>({})
	headerPresets = $state.raw<HeaderPresetDto[]>([])
	stats = $state.raw<ChannelStatDto[] | null>(null)
	loading = $state(true)
	error = $state<string | null>(null)
	query = $state('')

	#seq = 0

	rows = $derived(buildChannelRows(this.channels, this.monitors, this.stats))

	filtered = $derived.by(() => {
		const q = this.query.trim().toLowerCase()
		if (!q) return this.rows
		return this.rows.filter(
			(row) =>
				row.name.toLowerCase().includes(q) ||
				row.channelType.toLowerCase().includes(q) ||
				row.models.some((model) => model.toLowerCase().includes(q)),
		)
	})

	summary = $derived({
		total: this.rows.length,
		keys: this.rows.reduce((sum, row) => sum + row.keyCount, 0),
	})

	async load(): Promise<void> {
		const seq = ++this.#seq
		this.loading = true
		this.error = null
		try {
			const [channels, aliases, headerPresets, stats] = await Promise.all([
				listChannels(),
				listAliases().catch(() => null),
				listHeaderPresets().catch(() => [] as HeaderPresetDto[]),
				listChannelStats().catch(() => null as ChannelStatDto[] | null),
			])
			const settled = await Promise.allSettled(
				channels.map((channel) => getChannelMonitor(channel.key, 30, 30)),
			)
			if (seq !== this.#seq) return
			const monitors: Record<string, ChannelMonitorDto> = {}
			settled.forEach((result, index) => {
				if (result.status === 'fulfilled') monitors[channels[index].key] = result.value
			})
			this.channels = channels
			this.aliases = aliases
			this.headerPresets = headerPresets
			this.stats = stats
			this.monitors = monitors
		} catch (error) {
			if (seq !== this.#seq) return
			this.error = errorMessage(error)
		} finally {
			if (seq === this.#seq) this.loading = false
		}
	}

	async save(
		key: string | null,
		body: ChannelCreateRequest | ChannelUpdateRequest,
	): Promise<ChannelDto> {
		if (key) {
			const updated = await updateChannel(key, body as ChannelUpdateRequest)
			this.channels = this.channels.map((channel) =>
				channel.key === key ? updated : channel,
			)
			return updated
		}
		const created = await createChannel(body as ChannelCreateRequest)
		this.channels = [created, ...this.channels]
		return created
	}

	async probe(key: string, model?: string, prompt?: string): Promise<MonitorProbeResultDto> {
		const res = await probeChannelMonitor(key, model, prompt)
		try {
			const fresh = await getChannelMonitor(key, 30, 30)
			this.monitors = { ...this.monitors, [key]: fresh }
		} catch {
			// Ignore monitor refresh failure after probe
		}
		return res
	}

	async probeDraft(body: MonitorProbeDraftRequest): Promise<MonitorProbeResultDto> {
		return probeChannelMonitorDraft(body)
	}

	findRow(key: string): ChannelRow | undefined {
		return this.rows.find((row) => row.key === key)
	}
}
