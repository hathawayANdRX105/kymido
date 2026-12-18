// 别名页状态：别名列表 + 渠道列表合并成卡片行。
//
// `load` 容忍部分失败：别名列表是唯一必需的数据源；
// 渠道降级为空（卡片仍渲染，渠道徽标为空）。

import {
	createAlias,
	deleteAlias,
	errorMessage,
	listAliases,
	listChannels,
	updateAlias,
	type AliasCreateRequest,
	type AliasUpdateRequest,
	type ChannelDto,
	type ModelAliasDto,
} from '$api'
import { buildAliasRows } from './view_model.js'

export class AliasesStore {
	aliases = $state.raw<ModelAliasDto[]>([])
	channels = $state.raw<ChannelDto[]>([])
	loading = $state(true)
	error = $state<string | null>(null)
	query = $state('')

	#seq = 0

	rows = $derived(buildAliasRows(this.aliases, this.channels))

	filtered = $derived.by(() => {
		const q = this.query.trim().toLowerCase()
		if (!q) return this.rows
		return this.rows.filter((row) => row.name.toLowerCase().includes(q))
	})

	summary = $derived({
		total: this.rows.length,
		enabled: this.rows.filter((row) => row.enabled).length,
	})

	async load(): Promise<void> {
		const seq = ++this.#seq
		this.loading = true
		this.error = null
		try {
			const aliases = await listAliases()
			const [channels] = await Promise.all([
				listChannels().catch(() => [] as ChannelDto[]),
			])
			if (seq !== this.#seq) return
			this.aliases = aliases
			this.channels = channels
		} catch (error) {
			if (seq !== this.#seq) return
			this.error = errorMessage(error)
		} finally {
			if (seq === this.#seq) this.loading = false
		}
	}

	async save(key: string, body: AliasUpdateRequest): Promise<ModelAliasDto> {
		const updated = await updateAlias(key, body)
		this.aliases = this.aliases.map((alias) => (alias.key === key ? updated : alias))
		return updated
	}

	async create(body: AliasCreateRequest): Promise<ModelAliasDto> {
		let created: ModelAliasDto
		try {
			created = await createAlias(body)
		} catch (error) {
			this.error = errorMessage(error)
			throw error
		}
		// 先在本地发布新行之前，作废任何进行中的加载。
		++this.#seq
		this.aliases = [created, ...this.aliases.filter((alias) => alias.key !== created.key)]
		// 卡片行要关联渠道数据，因此完整重载也会顺带校正这些；若重载失败则保留乐观行。
		await this.load()
		return created
	}

	async remove(key: string): Promise<void> {
		try {
			await deleteAlias(key)
		} catch (error) {
			this.error = errorMessage(error)
			throw error
		}
		++this.#seq
		this.aliases = this.aliases.filter((alias) => alias.key !== key)
		await this.load()
	}
}
