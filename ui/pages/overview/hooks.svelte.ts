// 概览页状态：每个挂载的页面各持有一个 class 实例（Svelte 约定，用于共享
// 响应式状态——模块不得导出被重新赋值的 `$state`）。
//
// 职责：日趋势拉取、窗口化活跃用户统计、所选区间，以及页面渲染所需的派生
// 视图。渲染逻辑仍留在兄弟组件中。所有视图
// 由派生状态计算。

import { errorMessage, listTopUsers, listUsageTrend, type UsageTrendRowDto } from '$api'
import { dayWindow, todayUtc, utcDayAfter } from '$helper/time.js'
import {
	buildTrend,
	latestDayOf,
	summarize,
	type RangeDays,
	type TrendChart,
	type UsageTotals,
	type OverviewView,
} from './view_model.js'

/**
 * 趋势只拉取一次，窗口宽度足以覆盖最大的可选区间及其对照窗口；区间切换
 * 时只是重新派生趋势形态的数字，因此不会重新发起重量级查询，也不会闪动。
 * 该窗口也覆盖对比窗口所需的数据
 * ，避免闪烁。
 */
const TREND_FETCH_DAYS = 180

/** 与后端相同的钳制上限：触及该值说明真实数量 >= 50。 */
const TOP_USERS_LIMIT = 50

const IDLE_TOTALS: UsageTotals = {
	activeUsers: 0,
	previousActiveUsers: 0,
	activeUsersCapped: false,
}

export class OverviewStore {
	rows = $state.raw<UsageTrendRowDto[]>([])
	totals = $state<UsageTotals>(IDLE_TOTALS)
	range = $state<RangeDays>(30)
	loading = $state(true)
	error = $state<string | null>(null)

	#seq = 0
	#usersSeq = 0

	// 窗口结束于账本中最新的一天，而非墙上时钟：若账本停在“现在”之前数日，
	// 短区间就会被清空。
	anchor = $derived(latestDayOf(this.rows) ?? todayUtc())

	view: OverviewView = $derived(summarize(this.rows, this.range, this.totals, this.anchor))
	chart: TrendChart = $derived(buildTrend(this.rows, this.range, this.anchor))

	async load(): Promise<void> {
		const seq = ++this.#seq
		this.loading = true
		this.error = null
		try {
			// 两个端点都要求管理员权限：非管理员会话会拿到 403 信封，页面据此
			// 渲染错误状态。
			const rows = await listUsageTrend(TREND_FETCH_DAYS, 'day')
			if (seq !== this.#seq) return
			this.rows = rows
			this.loading = false
			await this.#loadTopUsers()
		} catch (error) {
			if (seq !== this.#seq) return
			this.error = errorMessage(error)
			this.loading = false
		}
	}

	/**
	 * 所选窗口及其之前等长窗口（变化的基准）内的去重用户数；随区间一起重新
	 * 拉取。
	 */
	async #loadTopUsers(): Promise<void> {
		const seq = ++this.#usersSeq
		try {
			const bounds = dayWindow(this.anchor, this.range)
			const [current, previous] = await Promise.all([
				listTopUsers(TOP_USERS_LIMIT, `${bounds.from}T00:00:00Z`, utcDayAfter(bounds.to)),
				listTopUsers(
					TOP_USERS_LIMIT,
					`${bounds.previousFrom}T00:00:00Z`,
					utcDayAfter(bounds.previousTo),
				),
			])
			if (seq !== this.#usersSeq) return
			this.totals = {
				activeUsers: current.length,
				previousActiveUsers: previous.length,
				// 任一窗口触及钳制上限，两个计数都只能视为下界。
				activeUsersCapped:
					current.length >= TOP_USERS_LIMIT || previous.length >= TOP_USERS_LIMIT,
			}
		} catch (error) {
			if (seq !== this.#usersSeq) return
			// 趋势已渲染；仅把统计失败呈现出来，不清空页面。
			// 页面其余部分保持可用。
			this.error = errorMessage(error)
		}
	}

	setRange(next: RangeDays): void {
		this.range = next
		void this.#loadTopUsers()
	}
}
