import { describe, expect, it } from 'vitest'
import en from '../../i18n/locales/en.json'
import zh from '../../i18n/locales/zh.json'
import { buildAliasChartModel } from './chart_model.js'
import type { AliasUsagePoint, AliasUsageWindow } from './usage_model.js'

const englishOther = en.relay.stats.chart.other
const chineseOther = zh.relay.stats.chart.other
const firstBucket = '2026-11-21T01:00:00+00:00'
const secondBucket = '2026-11-21T02:00:00+00:00'

function point(alias: string, bucket: string, tokens: number, calls: number): AliasUsagePoint {
	return { alias, bucket, tokens, calls }
}

const reservedPoints = [
	point('calls', secondBucket, 100, 2),
	point('bucket', firstBucket, 90, 3),
	point(englishOther, firstBucket, 80, 5),
	point(chineseOther, secondBucket, 70, 7),
	point('series:tail', firstBucket, 60, 11),
	point('series:alias:"calls"', secondBucket, 50, 13),
	point('folded-a', firstBucket, 20, 17),
	point('folded-b', secondBucket, 10, 19),
	point('__proto__', firstBucket, 5, 23),
	point('calls', firstBucket, 4, 29),
]

describe('防冲突的别名用量图表模型', () => {
	// Purpose：任意别名都不得覆盖结构性的 calls/bucket 字段或合成的尾部。
	// Scenario：六个命名系列包含形似保留字的键与一个名为 Other 的真实别名；三个别名被折叠。
	// Acceptance：每个身份都唯一，精确的原始合计与每个时间桶的指标都保留，尾部保持独立。
	it('为形似保留字的别名与折叠尾部保留精确的系列、时间桶与调用总数', () => {
		const model = buildAliasChartModel(reservedPoints, englishOther)
		expect(model.totals).toEqual({ tokens: 489, calls: 129 })
		expect(
			model.series.map(({ kind, label, tokens, calls, colorIndex }) => ({
				kind,
				label,
				tokens,
				calls,
				colorIndex,
			})),
		).toEqual([
			{ kind: 'alias', label: 'calls', tokens: 104, calls: 31, colorIndex: 1 },
			{ kind: 'alias', label: 'bucket', tokens: 90, calls: 3, colorIndex: 2 },
			{ kind: 'alias', label: englishOther, tokens: 80, calls: 5, colorIndex: 3 },
			{ kind: 'alias', label: chineseOther, tokens: 70, calls: 7, colorIndex: 4 },
			{ kind: 'alias', label: 'series:tail', tokens: 60, calls: 11, colorIndex: 5 },
			{ kind: 'alias', label: 'series:alias:"calls"', tokens: 50, calls: 13, colorIndex: 6 },
			{ kind: 'tail', label: englishOther, tokens: 35, calls: 59, colorIndex: 7 },
		])
		expect(new Set(model.series.map((series) => series.key)).size).toBe(7)
		expect(model.rows.map(({ bucket, tokens, calls }) => ({ bucket, tokens, calls }))).toEqual([
			{ bucket: firstBucket, tokens: 259, calls: 88 },
			{ bucket: secondBucket, tokens: 230, calls: 41 },
		])
		expect(new Set(model.rows.map((row) => row.key)).size).toBe(2)
		const calls = model.series.find(
			(series) => series.kind === 'alias' && series.label === 'calls',
		)!
		const otherAlias = model.series.find(
			(series) => series.kind === 'alias' && series.label === englishOther,
		)!
		const tail = model.series.find((series) => series.kind === 'tail')!
		const reservedTail = model.series.find(
			(series) => series.kind === 'alias' && series.label === 'series:tail',
		)!
		expect(calls.key).not.toBe('calls')
		expect(otherAlias.key).not.toBe(tail.key)
		expect(reservedTail.key).not.toBe(tail.key)
		expect(model.rows[0]?.values[calls.key]).toEqual({ tokens: 4, calls: 29 })
		expect(model.rows[1]?.values[calls.key]).toEqual({ tokens: 100, calls: 2 })
		expect(model.rows[0]?.values[otherAlias.key]).toEqual({ tokens: 80, calls: 5 })
		expect(model.rows[0]?.values[tail.key]).toEqual({ tokens: 25, calls: 40 })
		expect(model.rows[1]?.values[tail.key]).toEqual({ tokens: 10, calls: 19 })
	})

	// Purpose：语言切换只能改变聚合标签，不能改变其身份或某个真实别名。
	// Scenario：en 与 zh 的聚合标签分别与一个单独保留的真实别名相同。
	// Acceptance：data/keys/colors/totals 保持不变，且两组同标签仍是不同的系列。
	it('当尾部的本地化标签与真实别名相同时仍保持与语言无关的尾部标识', () => {
		const english = buildAliasChartModel(reservedPoints, englishOther)
		const chinese = buildAliasChartModel(reservedPoints, chineseOther)
		expect(chinese.rows).toEqual(english.rows)
		expect(chinese.totals).toEqual({ tokens: 489, calls: 129 })
		expect(
			chinese.series.map(({ key, kind, tokens, calls, colorIndex }) => ({
				key,
				kind,
				tokens,
				calls,
				colorIndex,
			})),
		).toEqual(
			english.series.map(({ key, kind, tokens, calls, colorIndex }) => ({
				key,
				kind,
				tokens,
				calls,
				colorIndex,
			})),
		)
		for (const [model, label] of [
			[english, englishOther],
			[chinese, chineseOther],
		] as const) {
			const matching = model.series.filter((series) => series.label === label)
			expect(matching.map((series) => series.kind)).toEqual(['alias', 'tail'])
			expect(new Set(matching.map((series) => series.key)).size).toBe(2)
			expect(
				model.series.filter((series) => series.kind === 'alias').map((series) => series.label),
			).toEqual([
				'calls',
				'bucket',
				englishOther,
				chineseOther,
				'series:tail',
				'series:alias:"calls"',
			])
		}
		expect(english.series.find((series) => series.kind === 'tail')?.label).toBe(englishOther)
		expect(chinese.series.find((series) => series.kind === 'tail')?.label).toBe(chineseOther)
	})

	// Purpose：切换窗口或源顺序不得重新分配别名/尾部身份，也不得归一化原始时间桶字符串。
	// Scenario：每个既有窗口承载相同流量，但原始时间桶形状不同且源顺序相反。
	// Acceptance：四种情形都保留精确合计、唯一的数据点/系列键、稳定的别名/尾部键与未经修改的输入。
	it('在四种窗口形态与语言切换下保留标识与原始时间桶', () => {
		const buckets = [
			{ key: '24h', values: [firstBucket, secondBucket] },
			{ key: '7d', values: ['2026-11-20', '2026-11-21'] },
			{ key: '4w', values: ['2026-W46', '2026-W47'] },
			{ key: '12m', values: ['2026-10', '2026-11'] },
		] as const
		const baseline = buildAliasChartModel(reservedPoints, englishOther)
		const baselineKeys = new Map(
			baseline.series
				.filter((series) => series.kind === 'alias')
				.map((series) => [series.label, series.key]),
		)
		const tailKey = baseline.series.find((series) => series.kind === 'tail')!.key
		for (const { key, values } of buckets) {
			const points = reservedPoints
				.map((entry) => ({
					...entry,
					bucket: entry.bucket === firstBucket ? values[0] : values[1],
				}))
				.reverse()
			const window: AliasUsageWindow = { key, points }
			const frozen = Object.freeze(window.points.map((entry) => Object.freeze({ ...entry })))
			const model = buildAliasChartModel(frozen, chineseOther)
			expect(model.totals).toEqual({ tokens: 489, calls: 129 })
			expect(model.rows.map((row) => row.bucket)).toEqual([...values])
			expect(model.rows.map(({ tokens, calls }) => ({ tokens, calls }))).toEqual([
				{ tokens: 259, calls: 88 },
				{ tokens: 230, calls: 41 },
			])
			expect(new Set(model.rows.map((row) => row.key)).size).toBe(2)
			expect(new Set(model.series.map((series) => series.key)).size).toBe(7)
			expect(model.series.find((series) => series.kind === 'tail')?.key).toBe(tailKey)
			for (const series of model.series.filter((entry) => entry.kind === 'alias')) {
				expect(series.key).toBe(baselineKeys.get(series.label))
			}
			expect(frozen).toEqual(points)
			expect(buildAliasChartModel(points, englishOther).rows.map((row) => row.key)).toEqual(
				model.rows.map((row) => row.key),
			)
		}
	})

	// Purpose：冲突修复不得静默改变既有的六个最大源数据点选取规则。
	// Scenario：这六个数据点都命名为同一个别名，而第七个命名为另一个别名。
	// Acceptance：剩下一个命名的聚合加上折叠后的尾部，合计精确并取相邻的调色板 token。
	it('当多个头部数据点属于同一别名时保留选取语义', () => {
		const points = [100, 99, 98, 97, 96, 95].map((tokens, index) =>
			point('repeated', `bucket-${index}`, tokens, 1),
		)
		points.push(point('folded', 'bucket-6', 94, 1))
		const model = buildAliasChartModel(points, englishOther)
		expect(
			model.series.map(({ kind, label, tokens, calls, colorIndex }) => ({
				kind,
				label,
				tokens,
				calls,
				colorIndex,
			})),
		).toEqual([
			{ kind: 'alias', label: 'repeated', tokens: 585, calls: 6, colorIndex: 1 },
			{ kind: 'tail', label: englishOther, tokens: 94, calls: 1, colorIndex: 2 },
		])
		expect(model.totals).toEqual({ tokens: 679, calls: 7 })
		expect(model.rows.map((row) => row.bucket)).toEqual([
			'bucket-0',
			'bucket-1',
			'bucket-2',
			'bucket-3',
			'bucket-4',
			'bucket-5',
			'bucket-6',
		])
	})

	// Purpose：形似原型/属性名的别名必须作为普通标签与数值系列值。
	// Scenario：六个保留的别名看起来都像 JavaScript 或行的属性名。
	// Acceptance：没有别名被丢弃，精确数值保留，行的结构字段保持原有类型。
	it('把形似原型与结构属性名的别名作为普通别名保留', () => {
		const points = ['__proto__', 'constructor', 'key', 'values', 'tokens', 'calls'].map((alias) =>
			point(alias, firstBucket, 7, 2),
		)
		const model = buildAliasChartModel(points, englishOther)
		expect(model.totals).toEqual({ tokens: 42, calls: 12 })
		expect(model.series).toHaveLength(6)
		expect(model.rows[0]?.bucket).toBe(firstBucket)
		expect(model.rows[0]?.tokens).toBe(42)
		expect(model.rows[0]?.calls).toBe(12)
		for (const series of model.series) {
			expect(model.rows[0]?.values[series.key]).toEqual({ tokens: 7, calls: 2 })
		}
		expect(new Set(model.series.map((series) => series.key)).size).toBe(6)
	})

	// Purpose：合成编码对不适合作原始属性/路径标识符的字符串必须保持单射。
	// Scenario：保留的别名包含空文本、分隔符、一个引号与一个未配对的 UTF-16 代理项。
	// Acceptance：六个都保持不同的键与精确数值，且不发生归一化或编码失败。
	it('让任意别名字符串互不重复且不作为结构键使用', () => {
		const aliases = ['', 'a:b', '"', '\ud800', 'series:tail', 'series:alias:""']
		const model = buildAliasChartModel(
			aliases.map((alias) => point(alias, firstBucket, 2, 1)),
			englishOther,
		)
		expect(model.series.map((series) => series.label)).toEqual(aliases)
		expect(new Set(model.series.map((series) => series.key)).size).toBe(6)
		expect(model.totals).toEqual({ tokens: 12, calls: 6 })
		expect(model.rows[0]?.bucket).toBe(firstBucket)
		for (const series of model.series) {
			expect(model.rows[0]?.values[series.key]).toEqual({ tokens: 2, calls: 1 })
		}
	})

	// Purpose：仅有调用的流量与空窗口必须保留既有的可见性，且不产生臆造用量。
	// Scenario：一个零令牌的第七个别名折叠进尾部，随后是一个空窗口。
	// Acceptance：尾部有其精确的调用数与零令牌；空输入不产生系列/行且合计为零。
	it('保留仅有调用的尾部并无臆造数据地处理空窗口', () => {
		const points = [6, 5, 4, 3, 2, 1].map((tokens, index) =>
			point(`alias-${index}`, firstBucket, tokens, 1),
		)
		points.push(point(englishOther, firstBucket, 0, 4))
		const model = buildAliasChartModel(points, englishOther)
		const tail = model.series.find((series) => series.kind === 'tail')!
		expect(model.totals).toEqual({ tokens: 21, calls: 10 })
		expect(tail).toMatchObject({ label: englishOther, tokens: 0, calls: 4, colorIndex: 7 })
		expect(model.rows[0]?.values[tail.key]).toEqual({ tokens: 0, calls: 4 })
		expect(model.rows[0]?.tokens).toBe(21)
		expect(model.rows[0]?.calls).toBe(10)
		expect(buildAliasChartModel([], chineseOther)).toEqual({
			series: [],
			rows: [],
			totals: { tokens: 0, calls: 0 },
		})
	})
})
