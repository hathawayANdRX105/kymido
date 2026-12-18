// 别名图表标识归属图表本身，而不是任意的别名或标签。
import type { AliasUsagePoint } from './usage_model.js'

const KEEP_SERIES = 6
const TAIL_KEY = 'series:tail'

interface AliasChartTotals {
	tokens: number
	calls: number
}

export interface AliasChartSeries extends AliasChartTotals {
	key: string
	kind: 'alias' | 'tail'
	label: string
	colorIndex: number
}

export interface AliasChartRow extends AliasChartTotals {
	key: string
	bucket: string
	values: Record<string, AliasChartTotals>
}

interface AliasChartModel {
	series: AliasChartSeries[]
	rows: AliasChartRow[]
	totals: AliasChartTotals
}

export function buildAliasChartModel(
	points: readonly AliasUsagePoint[],
	otherLabel: string,
): AliasChartModel {
	// 保留既有的“取来源点前六”选择，重复别名也一并保留。
	const keep = new Set(
		[...points]
			.sort((a, b) => b.tokens - a.tokens)
			.slice(0, KEEP_SERIES)
			.map((point) => point.alias),
	)
	const aliasToKey = new Map<string, string>()
	const named = new Map<string, AliasChartTotals>()
	const tail: AliasChartTotals = { tokens: 0, calls: 0 }
	const totals: AliasChartTotals = { tokens: 0, calls: 0 }
	for (const point of points) {
		let aggregate = tail
		if (keep.has(point.alias)) {
			// JSON 字符串编码是单射的，即使面对引号、分隔符与孤立代理项也成立。
			// 命名空间与 tail、行字段互不相交，且在窗口/语言间保持稳定。
			aliasToKey.set(point.alias, `series:alias:${JSON.stringify(point.alias)}`)
			aggregate = named.get(point.alias) ?? { tokens: 0, calls: 0 }
			named.set(point.alias, aggregate)
		} else {
			aliasToKey.set(point.alias, TAIL_KEY)
		}
		aggregate.tokens += point.tokens
		aggregate.calls += point.calls
		totals.tokens += point.tokens
		totals.calls += point.calls
	}

	const series: AliasChartSeries[] = [...named].map(([alias, aggregate], index) => ({
		key: aliasToKey.get(alias)!,
		kind: 'alias',
		label: alias,
		...aggregate,
		colorIndex: (index % KEEP_SERIES) + 1,
	}))
	if (tail.tokens > 0 || tail.calls > 0) {
		series.push({
			key: TAIL_KEY,
			kind: 'tail',
			label: otherLabel,
			...tail,
			colorIndex: Math.min(named.size + 1, KEEP_SERIES + 1),
		})
	}

	const byBucket = new Map<string, AliasChartRow>()
	for (const point of points) {
		let row = byBucket.get(point.bucket)
		if (!row) {
			row = {
				key: `bucket:${JSON.stringify(point.bucket)}`,
				bucket: point.bucket,
				tokens: 0,
				calls: 0,
				values: Object.fromEntries(series.map((entry) => [entry.key, { tokens: 0, calls: 0 }])),
			}
			byBucket.set(point.bucket, row)
		}
		const key = aliasToKey.get(point.alias) ?? TAIL_KEY
		const value = row.values[key] ?? (row.values[key] = { tokens: 0, calls: 0 })
		value.tokens += point.tokens
		value.calls += point.calls
		row.tokens += point.tokens
		row.calls += point.calls
	}
	// 沿用原先的原始字符串分桶顺序，不解析也不本地化日期。
	const rows = [...byBucket.values()].sort((a, b) => {
		if (a.bucket === b.bucket) return 0
		return a.bucket < b.bucket ? -1 : 1
	})
	return { series, rows, totals }
}
