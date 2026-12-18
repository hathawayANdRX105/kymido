<script lang="ts">
	// AliasUsageChart —— 堆叠用量柱状图（最多六个具名别名加一个“其他”尾段），
	// 叠加调用次数折线，时间窗口用 shadcn 标签组切换，
	// 悬停的数据桶通过弹窗列出各别名详情（色块 · 别名 ·
	// 用量 · 调用次数）。
	import * as Chart from '$kit/chart/index.js'
	import * as Card from '$kit/card/index.js'
	import * as Tabs from '$kit/tabs/index.js'
	import * as Popover from '$kit/popover/index.js'
	import { BarChart, Tooltip as TooltipPrimitive, type ChartState } from 'layerchart'
	import { scaleBand, scaleLinear } from 'd3-scale'
	import { cubicInOut } from 'svelte/easing'
	import { curveMonotoneX, line as d3Line } from 'd3-shape'
	import { t } from '$i18n/index.svelte.js'
	import { formatCompact } from '$helper/format.js'
	import type { AliasUsageWindow } from './usage_model.js'
	import { buildAliasChartModel, type AliasChartRow, type AliasChartSeries } from './chart_model.js'

	// ---------------------------------------------------------------------------
	// 属性
	// ---------------------------------------------------------------------------

	let { windows }: { windows: AliasUsageWindow[] } = $props()

	// ---------------------------------------------------------------------------
	// 调色板
	// ---------------------------------------------------------------------------

	/* 别名图层配色 —— 单一蓝色相，按图层所占百分比位置取样：
	 * 第一个系列（最底层）最浅，之后每个系列逐级加深，
	 * 与 shadcn 的 chart-token 顺序一致。色带刻意收窄，
	 * 让相邻图层读作柔和的明度阶梯，而不是割裂的色块。
	 * 两端取值定义在 tokens.css，并随主题预设变化：浅色
	 * 预设下最浅一档仍高于白色卡片上的 3:1 UI 对比底线，
	 * 深色预设则放宽色带。 */
	const RAMP_LIGHT = 'var(--chart-alias-ramp-light)'
	const RAMP_DARK = 'var(--chart-alias-ramp-dark)'

	// 调用次数与令牌量级差别巨大，因此折线单独走一根比例尺，
	// 颜色取中性前景色：随预设反转，且与每一层蓝色都区分得开，
	// 不引入第二个色相家族。
	const lineColor = 'var(--foreground)'

	// ---------------------------------------------------------------------------
	// 窗口选择
	// ---------------------------------------------------------------------------

	const WINDOWS = $derived([
		{ key: '24h', label: t('relay.stats.chart.tab_today') },
		{ key: '7d', label: t('relay.stats.chart.tab_week') },
		{ key: '4w', label: t('relay.stats.chart.tab_month') },
		{ key: '12m', label: t('relay.stats.chart.tab_year') },
	] as const)

	type WindowKey = (typeof WINDOWS)[number]['key']

	// 用户尚未选择窗口时，默认跟随最短且有数据的窗口 ——
	// 由 prop 派生，因此刷新后若数据桶覆盖范围变化，默认值随之移动，
	// 不会在内容已变的情况下仍停留在过时的标签页上。
	let pickedWindow = $state<WindowKey | null>(null)
	const fallbackWindow = $derived(
		(windows.find((window) => window.points.length > 0)?.key ?? '12m') as WindowKey,
	)
	const activeWindow = $derived<WindowKey>(pickedWindow ?? fallbackWindow)

	const active = $derived(
		windows.find((window) => window.key === activeWindow) ?? windows[0],
	)
	const activePoints = $derived(active?.points ?? [])

	function formatBucket(bucket: string, window: WindowKey): string {
		if (window === '24h') return bucket.slice(11, 16)
		if (window === '12m') return bucket.slice(0, 7)
		return bucket.slice(5, 10)
	}

	// ---------------------------------------------------------------------------
	// 图表模型与系列
	// ---------------------------------------------------------------------------

	const model = $derived(buildAliasChartModel(activePoints, t('relay.stats.chart.other')))
	const chartData = $derived(model.rows)

	// 系列在堆叠中的百分比位置。模型给出的 colorIndex 是
	// 从 1 起的槽位（具名图层在前，尾段在最后），同时也是 d3
	// 的堆叠顺序，因此最底层总能拿到最浅的一档。
	function seriesColor(entry: AliasChartSeries): string {
		const count = model.series.length
		const position = count <= 1 ? 0 : (entry.colorIndex - 1) / (count - 1)
		return `color-mix(in oklch, ${RAMP_LIGHT} ${Math.round((1 - position) * 100)}%, ${RAMP_DARK})`
	}

	// layerchart 系列保持模型顺序：堆叠与图例沿用
	// 取色时所用的同一标识顺序。
	const series = $derived(
		model.series.map((entry) => ({
			key: entry.key,
			label: entry.label,
			value: (item: AliasChartRow) => item.values[entry.key]?.tokens ?? 0,
			color: seriesColor(entry),
		})),
	)

	// ---------------------------------------------------------------------------
	// 提示框
	// ---------------------------------------------------------------------------

	let context: ChartState<AliasChartRow> | undefined = $state()

	// 悬停数据桶内各别名的拆解，按用量排序；在提示框片段中
	// 通过 layerchart 的图表上下文读取。
	function tooltipRows(hovered: AliasChartRow): {
		key: string
		alias: string
		tokens: number
		calls: number
		color: string
	}[] {
		const rows = model.series.map((entry) => ({
			key: entry.key,
			alias: entry.label,
			tokens: hovered.values[entry.key]?.tokens ?? 0,
			calls: hovered.values[entry.key]?.calls ?? 0,
			color: seriesColor(entry),
		}))
		return rows
			.filter((row) => row.tokens > 0 || row.calls > 0)
			.sort((a, b) => b.tokens - a.tokens)
	}

	const hoveredRow = $derived(context?.tooltip.data as AliasChartRow | undefined)
	const hoveredRows = $derived(hoveredRow ? tooltipRows(hoveredRow) : [])
	const hoveredTotals = $derived({
		tokens: hoveredRow?.tokens ?? 0,
		calls: hoveredRow?.calls ?? 0,
	})

	// ---------------------------------------------------------------------------
	// 调用次数折线
	// ---------------------------------------------------------------------------

	// 调用次数折线走自己的比例尺（调用次数远小于令牌数），
	// 但复用图表的 y 范围，绘制在图表的 marks 片段内。
	// 坐标位于图表自身的绘图空间，因此坐标轴边距由图表的
	// group 变换提供（绝对定位的浮层曾出现偏移，
	// 可能画到绘图区之外）。
	function callPointsFor(context: ChartState<AliasChartRow>) {
		const xScale = context.xScale
		const yRange = context.yScale.range() as [number, number]
		const min = Math.min(yRange[0], yRange[1])
		const max = Math.max(yRange[0], yRange[1])
		const maxCalls = Math.max(1, ...chartData.map((row) => row.calls)) * 1.1
		return chartData.map((row) => ({
			key: row.key,
			bucket: row.bucket,
			x: xScale(row.bucket) + (xScale.bandwidth ? xScale.bandwidth() / 2 : 0),
			y: max - (row.calls / maxCalls) * (max - min),
		}))
	}

	function callPathFor(context: ChartState<AliasChartRow>): string {
		return (
			d3Line<{ x: number; y: number }>()
				.x((point) => point.x)
				.y((point) => point.y)
				.curve(curveMonotoneX)(callPointsFor(context)) ?? ''
		)
	}

	// ---------------------------------------------------------------------------
	// 图表配置
	// ---------------------------------------------------------------------------

	const chartConfig = $derived({
		usage: { label: t('relay.stats.chart.usage') },
	} satisfies Chart.ChartConfig)
</script>

<Card.Root>
	<Card.Header class="flex flex-col items-stretch space-y-0 border-b p-0 sm:flex-row">
		<div class="flex flex-1 flex-col justify-center gap-1 px-6 py-5 sm:py-6">
			<Card.Title>{t('relay.stats.chart.title')}</Card.Title>
			<Card.Description>
				{t('relay.stats.chart.description_prefix')}
				{WINDOWS.find((window) => window.key === activeWindow)?.label}
				{t('relay.stats.chart.description_suffix')}
			</Card.Description>
			<Tabs.Root value={activeWindow} onValueChange={(v) => (pickedWindow = v as WindowKey)}>
				<Tabs.List class="mt-3">
					{#each WINDOWS as window (window.key)}
						<Tabs.Trigger value={window.key}>{window.label}</Tabs.Trigger>
					{/each}
				</Tabs.List>
			</Tabs.Root>
		</div>
		<div class="flex">
			<div
				data-active={true}
				class="data-[active=true]:bg-muted/50 relative z-30 flex flex-1 flex-col justify-center gap-1 border-t px-6 py-4 text-start even:border-s sm:border-s sm:border-t-0 sm:px-8 sm:py-6"
			>
				<span class="text-muted-foreground text-xs">{t('relay.stats.chart.tokens')}</span>
				<span class="text-lg leading-none font-bold tabular-nums sm:text-3xl">
					{formatCompact(model.totals.tokens)}
				</span>
			</div>
			<div
				class="relative z-30 flex flex-1 flex-col justify-center gap-1 border-t px-6 py-4 text-start even:border-s sm:border-s sm:border-t-0 sm:px-8 sm:py-6"
			>
				<span class="text-muted-foreground text-xs">{t('relay.stats.chart.calls')}</span>
				<span class="text-lg leading-none font-bold tabular-nums sm:text-3xl">
					{formatCompact(model.totals.calls)}
				</span>
			</div>
		</div>
	</Card.Header>
	<Card.Content class="px-2 sm:p-6">
		{#if chartData.length > 0}
			<div class="relative">
			<Chart.Container config={chartConfig} class="aspect-auto h-[280px] w-full">
				<BarChart
					bind:context
					data={chartData}
					xScale={scaleBand().padding(0.25)}
					x="bucket"
					axis="x"
					rule={false}
					series={series}
					seriesLayout="stack"
					legend
					props={{
						bars: {
							stroke: 'none',
							initialY: context?.height,
							initialHeight: 0,
							motion: {
								y: { type: 'tween', duration: 500, easing: cubicInOut },
								height: { type: 'tween', duration: 500, easing: cubicInOut },
							},
						},
						xAxis: {
							format: (value: string) => formatBucket(value, activeWindow),
							ticks: (scale: { domain: () => string[] }) => {
								const domain = scale.domain()
								const step = Math.max(1, Math.ceil(domain.length / 8))
								return domain.filter((_, index) => index % step === 0)
							},
						},
					}}
				>
					{#snippet aboveMarks({ context })}
						<path
							d={callPathFor(context)}
							fill="none"
							stroke={lineColor}
							stroke-width="2"
						/>
						{#each callPointsFor(context) as point (point.key)}
							<circle
								cx={point.x}
								cy={point.y}
								r="3.5"
								fill={lineColor}
								stroke="var(--popover)"
								stroke-width="1.5"
							/>
						{/each}
					{/snippet}
					{#snippet tooltip()}
						{#if hoveredRow}
						<TooltipPrimitive.Root variant="none">
						<div
							class="bg-popover text-popover-foreground ring-foreground/10 w-max max-w-[18rem] rounded-lg p-3 text-xs shadow-xl ring-1"
						>
							<p class="font-medium">
								{formatBucket(hoveredRow.bucket, activeWindow)}
							</p>
							<div class="mt-2 grid gap-1.5">
								{#each hoveredRows as row (row.key)}
									<div class="flex items-center justify-between gap-3">
										<span class="flex min-w-0 items-center gap-1.5">
											<span
												class="inline-block size-2.5 shrink-0 rounded-sm"
												style:background={row.color}
											></span>
											<span class="truncate">{row.alias}</span>
										</span>
										<span class="shrink-0 whitespace-nowrap tabular-nums">
											<span class="font-medium">{formatCompact(row.tokens)}</span>
											<span class="text-muted-foreground ms-2">{formatCompact(row.calls)}</span>
										</span>
									</div>
								{/each}
							</div>
							<div class="text-muted-foreground mt-2 flex justify-between border-t pt-1.5 text-[0.65rem]">
								<span>{t('relay.stats.chart.usage')} {formatCompact(hoveredTotals.tokens)}</span>
								<span>{t('relay.stats.chart.calls')} {formatCompact(hoveredTotals.calls)}</span>
							</div>
						</div>
						</TooltipPrimitive.Root>
						{/if}
					{/snippet}
				</BarChart>
			</Chart.Container>
			</div>
		{:else}
			<div class="text-muted-foreground flex h-[280px] items-center justify-center text-sm">
				{t('relay.stats.chart.empty')}
			</div>
		{/if}
	</Card.Content>
</Card.Root>
