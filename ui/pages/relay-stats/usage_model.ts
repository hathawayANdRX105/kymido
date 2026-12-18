// 统计页用量模型：把小时级趋势桶折叠成四个图表窗口。
//
// `usageWindows` 锚定到账本中最新的数据桶而非墙上时钟，使标签页在
// 开发数据早于当前时间时仍有数据；真实系统里最新桶即当前小时。
import type { UsageTrendRowDto } from '$api'

export interface AliasUsagePoint {
	alias: string
	bucket: string
	calls: number
	tokens: number
}

/** 用量图表中一个已预聚合的时间窗口。 */
export interface AliasUsageWindow {
	key: '24h' | '7d' | '4w' | '12m'
	points: AliasUsagePoint[]
}

const SPANS: Record<AliasUsageWindow['key'], number> = {
	'24h': 24 * 60 * 60 * 1000,
	'7d': 7 * 24 * 60 * 60 * 1000,
	'4w': 28 * 24 * 60 * 60 * 1000,
	'12m': 365 * 24 * 60 * 60 * 1000,
}

/** 按别名聚合的用量汇入四个图表窗口（24h / 7d / 4w / 12m）。 */
export function buildUsageWindows(trends: readonly UsageTrendRowDto[]): AliasUsageWindow[] {
	const windows: AliasUsageWindow[] = [
		{ key: '24h', points: [] },
		{ key: '7d', points: [] },
		{ key: '4w', points: [] },
		{ key: '12m', points: [] },
	]
	const latest = trends.reduce((max, row) => Math.max(max, new Date(row.bucket).getTime()), 0)
	const now = latest > 0 ? latest : Date.now()
	const byKey = new Map<string, Map<string, AliasUsagePoint>>()
	for (const window of windows) byKey.set(window.key, new Map())
	for (const row of trends) {
		const age = now - new Date(row.bucket).getTime()
		for (const window of windows) {
			if (age > SPANS[window.key]) continue
			const bucket =
				window.key === '24h'
					? row.bucket
					: window.key === '12m'
						? row.bucket.slice(0, 7)
						: row.bucket.slice(0, 10)
			const byAlias = byKey.get(window.key)!
			const point = byAlias.get(`${bucket}\u0000${row.model_name}`) ?? {
				alias: row.model_name,
				bucket,
				calls: 0,
				tokens: 0,
			}
			point.calls += row.calls
			point.tokens += row.tokens
			byAlias.set(`${bucket}\u0000${row.model_name}`, point)
		}
	}
	for (const window of windows) {
		window.points = [...(byKey.get(window.key)?.values() ?? [])]
	}
	return windows
}
