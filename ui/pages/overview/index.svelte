<script lang="ts" module>
	import OverviewSkeleton from './overview_skeleton.svelte'
	export const skeleton = OverviewSkeleton
</script>

<script lang="ts">
	// 概览页（#overview）：控制台的落地面板 —— 平台总量以
	// 指标卡片呈现，外加每日消费趋势。数据来自管理员作用域的
	// 仪表盘汇总与每日用量趋势；这里只读，不做写操作。
	import { onMount } from 'svelte'
	import { RefreshButton } from '$kit/action-icon/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { SkeletonScope } from '$kit/skeleton/index.js'
	import { Alert, AlertDescription } from '$kit/alert/index.js'
	import { ScrollSection } from '$kit/scroll-section/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { usePageActions } from '$shell/page_actions.svelte.js'
	import { OverviewStore } from './hooks.svelte.js'
	import OverviewMetrics from './overview_metrics.svelte'
	import UsageChart from './usage_chart.svelte'

	const store = new OverviewStore()

	onMount(() => {
		store.load()
	})

	// 移动端 dock 在动作菜单下给出同一个刷新命令；
	// 顶栏按钮则保留给桌面端。
	const pageActions = usePageActions()
	$effect(() => {
		pageActions.set([
			{
				id: 'refresh',
				label: t('relay.overview.refresh'),
				icon: 'refresh-cw',
				disabled: store.loading,
				busy: store.loading,
				onSelect: () => store.load(),
			},
		])
		return () => pageActions.clear()
	})

	// 显式给出数据日期，因为趋势可能落后于墙上时钟。
	const freshness = $derived(
		store.view.anchor ? formatKey('relay.overview.freshness', { date: store.view.anchor }) : '',
	)
</script>

<!--
	DOM 分层（自上而下）—— 标记结构调整时请同步此图：

	  div.space-y-4                  页面栈（整个面板）
	  ├─ header row                  标题 + 刷新按钮（移动端为 dock 菜单）
	  │  ├─ title block              h1，下一行是描述
	  │  └─ action group             新鲜度提示（数据日期）
	  ├─ Alert (destructive)         加载失败，仅当 store.error 有值时
	  └─ body branch
	     ├─ skeleton grid            仅首次渲染（加载中，尚无数据）
	     └─ div (default)
	        ├─ OverviewMetrics       四卡片网格（overview-metrics.svelte）
	        └─ UsageChart            趋势卡片 + 区间切换（usage-chart.svelte）
-->
<SkeletonScope loading={store.loading}>
	<div class="space-y-4">
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
		<div class="contents">
			<h1 class="order-1 text-2xl font-semibold tracking-tight">{t('relay.overview.title')}</h1>
			<p class="order-3 basis-full text-muted-foreground text-sm">{t('relay.overview.description')}</p>
		</div>
		<div class="order-2 flex items-center gap-2">
			{#if freshness}
				<span class="text-muted-foreground text-xs">{freshness}</span>
			{/if}
			<RefreshButton
				action={() => store.load()}
				disabled={store.loading}
				text={t('relay.overview.refresh')}
				variant="outline" size="sm"
				iconSize={14}
			/>
		</div>
	</div>

	{#if store.error}
		<Alert variant="destructive">
			<Icon name="alert-circle" size={16} />
			<AlertDescription>{store.error}</AlertDescription>
		</Alert>
	{/if}

		<ScrollSection id="overview-metrics" title={t('relay.overview.section.metrics')}>
			<OverviewMetrics view={store.view} />
		</ScrollSection>
		<ScrollSection id="overview-trend" title={t('relay.overview.chart.title')}>
			<UsageChart
				chart={store.chart}
				range={store.range}
				showTitle={false}
				onRangeChange={(next) => store.setRange(next)}
			/>
		</ScrollSection>
</div>
</SkeletonScope>
