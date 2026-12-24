// 预设抽屉状态：按种类加载、创建、改内容与删除。
import {
	createPreset,
	deletePreset,
	errorMessage,
	listPresets,
	updatePreset,
	type PresetCreateRequest,
	type PresetDto,
	type PresetUpdateRequest,
} from '$api'

export class PresetsStore {
	items = $state.raw<PresetDto[]>([])
	loading = $state(true)
	error = $state<string | null>(null)

	#seq = 0
	#kind = ''

	async load(kind: string): Promise<void> {
		const seq = ++this.#seq
		this.#kind = kind
		this.loading = true
		this.error = null
		try {
			const rows = await listPresets(kind)
			if (seq !== this.#seq) return
			this.items = rows
		} catch (error) {
			if (seq !== this.#seq) return
			this.error = errorMessage(error)
		} finally {
			if (seq === this.#seq) this.loading = false
		}
	}

	async create(body: PresetCreateRequest): Promise<void> {
		await createPreset(body)
		await this.load(body.kind)
	}

	async update(key: string, body: PresetUpdateRequest): Promise<void> {
		await updatePreset(key, body)
		await this.load(this.#kind)
	}

	async remove(key: string): Promise<void> {
		await deletePreset(key)
		await this.load(this.#kind)
	}
}
