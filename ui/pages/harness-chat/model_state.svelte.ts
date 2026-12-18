// 模型菜单与配置面板共享的状态：渠道/模型目录、当前选择、保存动作。
// 选择写进后端单行 harness_selection；渠道与能力来自 channel + harness_model。
import {
	harnessModels,
	harnessSaveModel,
	harnessSelectModel,
	type HarnessChannelView,
	type HarnessModelSaveRequest,
	type HarnessModelView,
	type HarnessSelection,
	type ThinkingLevel,
} from '$api'

export class HarnessModelState {
	channels = $state<HarnessChannelView[]>([])
	selected = $state<HarnessSelection>({ channel_key: '', model: '', thinking: 'off' })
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
			const body = await harnessModels()
			this.channels = body.channels
			this.selected = body.selected
			this.loaded = true
		} catch (error) {
			this.error = error instanceof Error ? error.message : String(error)
		} finally {
			this.loading = false
		}
	}

	/** 乐观更新选择；失败时回滚并抛出，让调用方决定是否提示。 */
	async select(channelKey: string, model: string, thinking: ThinkingLevel): Promise<void> {
		const previous = this.selected
		this.selected = { channel_key: channelKey, model, thinking }
		try {
			await harnessSelectModel(this.selected)
		} catch (error) {
			this.selected = previous
			this.error = error instanceof Error ? error.message : String(error)
			throw error
		}
	}

	async save(input: HarnessModelSaveRequest): Promise<void> {
		await harnessSaveModel(input)
		await this.refresh()
	}
}

export const harnessModelState = new HarnessModelState()
