// 统计页状态：只拉用量趋势，图表窗口由 usage_model 派生。
import { errorMessage, listUsageTrend, type UsageTrendRowDto } from '$api'
import { buildUsageWindows } from './usage_model.js'

export class StatsStore {
	trends = $state.raw<UsageTrendRowDto[]>([])
	loading = $state(true)
	error = $state<string | null>(null)

	#seq = 0

	windows = $derived(buildUsageWindows(this.trends))

	async load(): Promise<void> {
		const seq = ++this.#seq
		this.loading = true
		this.error = null
		try {
			const trends = await listUsageTrend().catch(() => [] as UsageTrendRowDto[])
			if (seq !== this.#seq) return
			this.trends = trends
		} catch (error) {
			if (seq !== this.#seq) return
			this.error = errorMessage(error)
		} finally {
			if (seq === this.#seq) this.loading = false
		}
	}
}
