// format — 控制台页面共用的数字展示。
//
// 配额单位与后端保持一致：500_000 内部单位 = $1（控制台统一的美元约定）。
// 这里的格式化函数全部为纯函数且不依赖 locale，页面可直接拼接文案，
// 无需自行换算单位。

export const QUOTA_PER_USD = 500_000

/** 内部配额单位 → 紧凑美元金额（`$1.2K`、`$3.4M`、`$12.00`）。 */
export function formatUsdCompact(quota: number): string {
	const value = Number.isFinite(quota) ? quota / QUOTA_PER_USD : 0
	const magnitude = Math.abs(value)
	if (magnitude >= 10_000_000_000) return `$${(value / 1_000_000_000).toFixed(1)}B`
	if (magnitude >= 10_000_000) return `$${(value / 1_000_000).toFixed(1)}M`
	if (magnitude >= 10_000) return `$${(value / 1_000).toFixed(1)}K`
	return `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

/** 普通计数 → 紧凑展示（`1.2K`、`3.4M`）；小数值保持精确原值。 */
export function formatCount(value: number): string {
	const count = Number.isFinite(value) ? value : 0
	const magnitude = Math.abs(count)
	if (magnitude >= 1_000_000_000) return `${(count / 1_000_000_000).toFixed(1)}B`
	if (magnitude >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M`
	if (magnitude >= 10_000) return `${(count / 1_000).toFixed(1)}K`
	return String(Math.round(count))
}

/**
 * 图表数量按 k/m/b/t 量纲压缩：小于 1000 时原样输出，否则保留一位小数并
 * 去掉末尾的 `.0`（`24.6k`、`1.1b`、`2k`）。
 * 小写后缀是有意为之，便于密集的指标卡片展示；`formatCount` 与 `formatQuota`
 * 仍沿用大写的 K/M/B 约定。
 */
export function formatCompact(value: number): string {
	if (!Number.isFinite(value)) return '—'
	const abs = Math.abs(value)
	if (abs < 1000) return `${value}`
	const units: [number, string][] = [
		[1e12, 't'],
		[1e9, 'b'],
		[1e6, 'm'],
		[1e3, 'k'],
	]
	const [factor, suffix] = units.find(([scale]) => abs >= scale)!
	const scaled = (value / factor).toFixed(1)
	return `${scaled.endsWith('.0') ? scaled.slice(0, -2) : scaled}${suffix}`
}

/** formatCompact 的量纲后缀，供按单位着色。 */
export type CompactUnit = '' | 'k' | 'm' | 'b' | 't'

export function compactUnit(value: number): CompactUnit {
	const suffix = formatCompact(value).slice(-1)
	return suffix === 'k' || suffix === 'm' || suffix === 'b' || suffix === 't' ? suffix : ''
}

/**
 * `current` 相对 `previous` 的变化，输出带符号的百分比字符串。
 * 无基准时返回 `null`：上一个统计窗口没有数据时，环比变化无从定义。
 * 该情况下 `formatDelta` 返回空值。
 */
export function formatDelta(current: number, previous: number): string | null {
	if (!Number.isFinite(current) || !Number.isFinite(previous) || previous <= 0) return null
	const pct = ((current - previous) / previous) * 100
	const sign = pct >= 0 ? '+' : ''
	return `${sign}${pct.toFixed(1)}%`
}

/** 紧凑的内部配额展示，使用原始单位（`1.0K`、`2.5M`、`1.2B`）。 */
export function formatQuota(quota: number): string {
	const value = Number.isFinite(quota) ? quota : 0
	const magnitude = Math.abs(value)
	if (magnitude >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(1)}B`
	if (magnitude >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
	if (magnitude >= 1_000) return `${(value / 1_000).toFixed(1)}K`
	return value.toFixed(1)
}

/** 毫秒延迟 → `123 ms`；`null`（无采样）渲染为破折号。 */
export function formatMs(value: number | null): string {
	return value === null ? '—' : `${Math.round(value)} ms`
}

/**
 * 毫秒 → 粗略时长：`123 ms`、`1.5 s`、`2.3 min`、`1.2 h`。
 * 探针/响应延迟（仅秒级）请使用 `formatLatency`。
 */
export function formatDuration(value: number | null): string {
	if (value === null || !Number.isFinite(value)) return '—'
	const abs = Math.abs(value)
	if (abs < 1000) return `${Math.round(value)} ms`
	if (abs < 60_000) return `${(value / 1000).toFixed(1)} s`
	if (abs < 3_600_000) return `${(value / 60_000).toFixed(1)} min`
	return `${(value / 3_600_000).toFixed(1)} h`
}

/** 延迟 → 一秒内输出 `123 ms`，否则 `1.48 s`；`null` 输出破折号。 */
export function formatLatency(value: number | null): string {
	if (value === null) return '—'
	return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`
}

/** 计费倍率，带控制台的 × 前缀（`×1.25`）。 */
export function formatMultiplier(value: number): string {
	return `x${value.toFixed(2)}`
}

/** 每秒令牌数，保留一位小数；`null`（无采样）渲染为破折号。 */
export function formatTps(value: number | null): string {
	return value === null ? '—' : value.toFixed(1)
}

/** 0..1 比例 → `99.5%`；`null`（无采样）渲染为破折号。 */
export function formatPercent(value: number | null): string {
	if (value === null || !Number.isFinite(value)) return '—'
	return `${(value * 100).toFixed(1)}%`
}

/** 正的每千美元价格 → `$0.0040`；零或非有限值渲染为破折号。 */
export function formatPrice(value: number): string {
	if (!Number.isFinite(value) || value <= 0) return '—'
	return `$${value.toFixed(4)}`
}

/** 令牌上下文窗口 → `1.0M`、`128K` 或原值；空值渲染为破折号。 */
export function formatContext(value: number | null): string {
	if (!value || value <= 0) return '—'
	if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
	if (value >= 1_000) return `${Math.round(value / 1_000)}K`
	return String(value)
}

/** 带符号的环比变化，供指标卡片徽标使用。 */
export interface Delta {
	text: string
	direction: 'up' | 'down' | 'flat'
}

/** 徽标专用的 `formatDelta`；基准不可用时返回 `null`。 */
export function toDelta(current: number, previous: number): Delta | null {
	const text = formatDelta(current, previous)
	if (text === null) return null
	return { text, direction: text.startsWith('-') ? 'down' : 'up' }
}

/** 紧凑耗时：`536ms`、`1.79s`、`35.00m`；最多两位小数。 */
export function formatCompactDuration(value: number): string {
	if (!Number.isFinite(value)) return '—'
	if (value < 1_000) return `${Math.round(value)}ms`
	if (value < 60_000) return `${(value / 1_000).toFixed(2)}s`
	return `${(value / 60_000).toFixed(2)}m`
}

/** 限长展示并追加省略号；完整值应放在 `title` 中。 */
export function truncateText(value: string, limit: number): string {
	return value.length > limit ? `${value.slice(0, limit)}...` : value
}
