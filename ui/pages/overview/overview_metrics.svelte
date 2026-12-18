<script lang="ts">
	// 总览指标行。四个面板都遵循同一套文案结构（统一规则，
	// 新增面板时也要保持）：
	//   第 1 行（标签）   — 只写简称，绝不写时间段；
	//   最后一行（说明）   — 覆盖范围内数字所跨的周期。
	// 中间的徽标与主标题是环比增量，
	// 自身不携带任何绝对时间。
	import { MetricCard } from '$kit/metric-card/index.js'
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { formatCount, formatUsdCompact } from '$helper/format.js'
	import type { OverviewView } from './view_model.js'

	let { view }: { view: OverviewView } = $props()

	const period = $derived(view.window)

	const quotaHeadline = $derived(
		period.quotaDelta
			? formatKey('relay.overview.footer.vs_previous', { delta: period.quotaDelta.text })
			: formatKey('relay.overview.footer.no_baseline'),
	)
	const callsHeadline = $derived(
		period.callsDelta
			? formatKey('relay.overview.footer.vs_previous', { delta: period.callsDelta.text })
			: formatKey('relay.overview.footer.no_baseline'),
	)
	const usageHeadline = $derived(
		period.tokensDelta
			? formatKey('relay.overview.footer.vs_previous', { delta: period.tokensDelta.text })
			: formatKey('relay.overview.footer.no_baseline'),
	)
	// 截断后的计数只是下界：“无基线”会是虚假表述，因此
	// 截断情形直接说明上限，而不是比较两个“50+”。
	const usersHeadline = $derived(
		view.totals.activeUsersCapped
			? formatKey('relay.overview.footer.users_capped')
			: view.activeUsersDelta
				? formatKey('relay.overview.footer.vs_previous', { delta: view.activeUsersDelta.text })
				: formatKey('relay.overview.footer.no_baseline'),
	)
</script>

<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
	<MetricCard
		label={t('relay.overview.metric.quota')}
		value={formatUsdCompact(period.quota)}
		trend={period.quotaDelta ?? undefined}
		headline={quotaHeadline}
		note={formatKey('relay.overview.footer.window_quota', { days: period.days })}
	/>
	<MetricCard
		label={t('relay.overview.metric.calls')}
		value={formatCount(period.calls)}
		trend={period.callsDelta ?? undefined}
		headline={callsHeadline}
		note={formatKey('relay.overview.footer.window_calls', { days: period.days })}
	/>
	<MetricCard
		label={t('relay.overview.metric.total_usage')}
		value={formatCount(period.tokens)}
		trend={period.tokensDelta ?? undefined}
		headline={usageHeadline}
		note={formatKey('relay.overview.footer.window_usage', { days: period.days })}
	/>
	<MetricCard
		label={t('relay.overview.metric.active_users')}
		value={view.totals.activeUsersCapped
			? `${formatCount(view.totals.activeUsers)}+`
			: formatCount(view.totals.activeUsers)}
		trend={view.activeUsersDelta ?? undefined}
		headline={usersHeadline}
		note={formatKey('relay.overview.footer.window_users', { days: period.days })}
	/>
</div>
