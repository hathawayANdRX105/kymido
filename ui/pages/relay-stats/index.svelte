<script lang="ts">
	// 统计页（#stats）：别名用量图表。数据在 hooks 里加载并派生窗口。
	import { onMount } from 'svelte'
	import { Alert, AlertDescription } from '$kit/alert/index.js'
	import { SkeletonScope } from '$kit/skeleton/index.js'
	import { Icon } from '$ui/icon/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { StatsStore } from './hooks.svelte.js'
	import AliasUsageChart from './alias_usage_chart.svelte'

	// 页面状态：数据 store；挂载后加载趋势。
	const store = new StatsStore()

	onMount(() => {
		void store.load()
	})
</script>

<SkeletonScope loading={store.loading}>
<div class="space-y-4">
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
		<div class="contents">
			<h1 class="order-1 text-2xl font-semibold tracking-tight">{t('relay.stats.title')}</h1>
			<p class="order-3 basis-full text-muted-foreground text-sm">{t('relay.stats.description')}</p>
		</div>
	</div>

	{#if store.error}
		<Alert variant="destructive">
			<Icon name="alert-circle" size={16} />
			<AlertDescription>{store.error}</AlertDescription>
		</Alert>
	{/if}

	<AliasUsageChart windows={store.windows} />
</div>
</SkeletonScope>
