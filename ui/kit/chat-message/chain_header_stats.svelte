<script lang="ts">
	// 完成态头部第二行：思考/工具/失败工具统计 + 右侧耗时。
	// 不加左侧空槽：第一项统计的图标直接落在列表图标列上（与 goal 图标对齐）。
	import { formatKey } from '$i18n/index.svelte.js'
	import { Icon, type IconName } from '$ui/icon/index.js'
	import ChainHeaderRow from './chain_header_row.svelte'
	import RollingNumber from './rolling_number.svelte'
	import { chainWorkCounts, type ChainWork } from './chain_work.js'

	let { work, elapsedLabel }: { work: ChainWork; elapsedLabel: string } = $props()

	const counts = $derived(chainWorkCounts(work))

	type StatItem = { key: string; icon: IconName; value: number; label: string; tone?: string }
	const stats = $derived.by(() => {
		const items: StatItem[] = []
		if (counts.reasoning > 0) {
			items.push({
				key: 'reasoning',
				icon: 'brain',
				value: counts.reasoning,
				label: formatKey('kit.chat.think_count', { n: counts.reasoning }),
			})
		}
		if (counts.tools > 0) {
			items.push({
				key: 'tool',
				icon: 'wrench',
				value: counts.tools,
				label: formatKey('kit.chat.tool_count', { n: counts.tools }),
			})
		}
		if (counts.failedTools > 0) {
			items.push({
				key: 'tool-failed',
				icon: 'alert-circle',
				value: counts.failedTools,
				label: formatKey('kit.chat.tool_failed_count', { n: counts.failedTools }),
				tone: 'text-destructive',
			})
		}
		return items
	})
</script>

{#if stats.length > 0 || elapsedLabel}
	<ChainHeaderRow data-chain-secondary>
		{#each stats as stat, index (stat.key)}
			{#if index > 0}
				<span class="shrink-0" aria-hidden="true">·</span>
			{/if}
			<span class="flex shrink-0 items-center gap-2" data-chain-stats>
				<Icon name={stat.icon} size={16} class="size-4 {stat.tone ?? 'text-muted-foreground/80'}" />
				<RollingNumber value={stat.value} label={stat.label} class={stat.tone} />
			</span>
		{/each}
		{#snippet trailing()}
			{#if elapsedLabel}
				<span class="whitespace-nowrap tabular-nums">{elapsedLabel}</span>
			{/if}
		{/snippet}
	</ChainHeaderRow>
{/if}
