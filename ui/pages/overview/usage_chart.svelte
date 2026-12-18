<script lang="ts">
	// 概览用量图表——每日支出以堆叠面积呈现，每个模型一个系列
	//（排行榜头部）加上折叠后的尾部。基于 shadcn 图表封装
	//（`$kit/chart`），因此颜色来自 `--chart-*` 主题令牌，
	// 提示与图例沿用统一的仪表盘外观。
	import { Area, AreaChart, LinearGradient } from 'layerchart'
	import { scaleUtc } from 'd3-scale'
	import { curveNatural } from 'd3-shape'
	import * as Card from '$kit/card/index.js'
	import * as Chart from '$kit/chart/index.js'
	import * as ToggleGroup from '$kit/toggle-group/index.js'
	import * as Select from '$kit/select/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { formatUsdCompact } from '$helper/format.js'
	import type { RangeDays, TrendChart, TrendSeries } from './view_model.js'

	// 受控组件：页面拥有范围（它还驱动指标
	// 卡片），因此选择只向上报告，而不写入
	// 绑定的 store 字段——直接写入会绕过 `store.setRange`，
	// 使窗口化的用户总量停留在上一个范围。
	let {
		chart,
		range,
		onRangeChange,
		showTitle = true,
	}: {
		chart: TrendChart
		range: RangeDays
		onRangeChange: (next: RangeDays) => void
		showTitle?: boolean
	} = $props()

	const RANGES: RangeDays[] = [7, 30, 90]

	// 不是 `$derived`：`t()` 在下面的派生计算中读取，因此切换语言
	// 仍会通过它们所读的 i18n 状态重新运行。
	function seriesLabel(series: TrendSeries): string {
		if (series.kind === 'others') return t('relay.overview.chart.others')
		return series.label || t('relay.overview.chart.unattributed')
	}

	const series = $derived(
		chart.series.map((item) => ({
			key: item.key,
			label: seriesLabel(item),
			color: item.color,
		})),
	)

	const config = $derived(
		Object.fromEntries(
			chart.series.map((item) => [item.key, { label: seriesLabel(item), color: item.color }]),
		),
	)

	const isEmpty = $derived(chart.total <= 0)

	function selectRange(next: string): void {
		const days = Number(next)
		if (days === 7 || days === 30 || days === 90) onRangeChange(days)
	}
</script>

<Card.Root class="@container/card">
	<Card.Header>
		{#if showTitle}<Card.Title>{t('relay.overview.chart.title')}</Card.Title>{/if}
		<Card.Description>
			{formatKey('relay.overview.chart.description', {
				days: range,
				total: formatUsdCompact(chart.total),
			})}
		</Card.Description>
		<Card.Action>
			<!-- 宽卡片使用分段控件；窄卡片回退到
			     紧凑的选择器，使标题不会被三个按钮
			     挤扁（与 shadcn 仪表盘区块相同的响应式组合）。 -->
			<ToggleGroup.Root
				type="single"
				value={String(range)}
				variant="outline"
				size="sm"
				class="hidden *:data-[slot=toggle-group-item]:px-3 @[560px]/card:flex"
				onValueChange={(next) => selectRange(next ?? '')}
			>
				{#each RANGES as days (days)}
					<ToggleGroup.Item value={String(days)}>
						{t(`relay.overview.chart.range_${days}`)}
					</ToggleGroup.Item>
				{/each}
			</ToggleGroup.Root>
			<Select.Root
				type="single"
				value={String(range)}
				onValueChange={(next) => selectRange(next ?? '')}
			>
				<Select.Trigger
					size="sm"
					class="w-32 @[560px]/card:hidden"
					aria-label={t('relay.overview.chart.range_label')}
				>
					{t(`relay.overview.chart.range_${range}`)}
				</Select.Trigger>
				<Select.Content>
					{#each RANGES as days (days)}
						<Select.Item value={String(days)}>
							{t(`relay.overview.chart.range_${days}`)}
						</Select.Item>
					{/each}
				</Select.Content>
			</Select.Root>
		</Card.Action>
	</Card.Header>
	<Card.Content class="px-2 pt-2 sm:px-4">
		{#if isEmpty}
			<div
				class="text-muted-foreground flex h-[240px] items-center justify-center text-sm"
				role="status"
			>
				{t('relay.overview.chart.empty')}
			</div>
		{:else}
			<Chart.Container {config} class="aspect-auto h-[240px] w-full">
				<!-- 数据点是 UTC 午夜。若不显式指定 scale，layerchart
				     会推断 `scaleTime`（本地时区），因此刻度/吸附/高亮落在
				     本地午夜——与数据点相差整整一个时区。`scaleUtc`
				     让刻度、吸附目标、悬停线和数据点处于同一根轴。 -->
				<AreaChart
					legend
					data={chart.points}
					x="date"
					xScale={scaleUtc()}
					{series}
					seriesLayout="stack"
					props={{
						// UTC 日键，因此轴读的是后端分组所用的相同桶。
						// 7 天视图把刻度钉在每个数据点上：自动刻度落在
						// 12 小时边界上，既重复了日标签，又把标签
						// 拉离它们所属的数据点。
						xAxis: {
							ticks: range === 7 ? chart.points.map((point) => point.date) : undefined,
							format: (value: Date) => value.toISOString().slice(5, 10),
						},
						// 无 y 轴标签：支出尺度提供的信息不比悬停
						// 提示更多（与 shadcn 区块相同）。
						yAxis: { format: () => '' },
					}}
				>
					{#snippet marks({ context })}
						<!-- 每个系列一个颜色令牌，同时驱动描边和
						     渐变填充，因此线条绝不会与其区域不一致。 -->
						{#each context.series.visibleSeries as visible (visible.key)}
							<LinearGradient
								stops={[
									visible.color ?? '',
									`color-mix(in lch, ${visible.color} 10%, transparent)`,
								]}
								vertical
							>
								{#snippet children({ gradient })}
									<Area
										seriesKey={visible.key}
										curve={curveNatural}
										fillOpacity={0.4}
										line={{ class: 'stroke-1' }}
										motion="tween"
										{...visible.props}
										fill={gradient}
									/>
								{/snippet}
							</LinearGradient>
						{/each}
					{/snippet}
					{#snippet tooltip()}
						<Chart.Tooltip
							indicator="line"
							labelFormatter={(value: Date) => value.toISOString().slice(0, 10)}
						>
							{#snippet formatter({ value, name, item })}
								<div class="flex w-full items-center gap-2">
									<span
										class="size-2.5 shrink-0 rounded-[2px]"
										style:background-color={item.color}
									></span>
									<span class="text-muted-foreground flex-1">{name}</span>
									<span class="font-mono font-medium tabular-nums">
										{formatUsdCompact(Number(value))}
									</span>
								</div>
							{/snippet}
						</Chart.Tooltip>
					{/snippet}
				</AreaChart>
			</Chart.Container>
		{/if}
	</Card.Content>
</Card.Root>
