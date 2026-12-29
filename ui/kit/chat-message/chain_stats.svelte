<script lang="ts">
	// 完成态的统计行：思考/工具/失败次数 + 耗时。
	// 放在最终回复下方、与复制按钮同一行（工作记录面板外面），不占用面板头部那一行。
	import { formatKey } from '$i18n/index.svelte.js'
	import { Icon, type IconName } from '$ui/icon/index.js'
	import RollingNumber from './rolling_number.svelte'
	import { chainWorkCounts, type ChainWork } from './chain_work.js'

	let {
		work,
		elapsedLabel,
		class: className,
	}: {
		work: ChainWork
		elapsedLabel: string
		class?: string
	} = $props()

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
	<span class="flex min-w-0 items-center gap-2 text-xs text-muted-foreground" data-chain-stats>
		{#each stats as stat, index (stat.key)}
			{#if index > 0}
				<span class="shrink-0" aria-hidden="true">·</span>
			{/if}
			<span class="flex shrink-0 items-center gap-1 {className}">
				<Icon name={stat.icon} size={13} class={stat.tone ?? 'text-muted-foreground/80'} />
				<RollingNumber value={stat.value} label={stat.label} class={stat.tone} />
			</span>
		{/each}
		{#if elapsedLabel}
			{#if stats.length > 0}
				<span class="shrink-0" aria-hidden="true">·</span>
			{/if}
			<span class="shrink-0 whitespace-nowrap tabular-nums">{elapsedLabel}</span>
		{/if}
	</span>
{/if}
