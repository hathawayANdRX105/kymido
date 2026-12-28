<script lang="ts">
	// 主线目标条目：goal 工具的 set/update 结果。图标为 pulsoicon goal（outline）。
	import { t } from '$i18n/index.svelte.js'
	import { ChainOfThoughtStep } from '$kit/chain-of-thought/index.js'
	import type { GoalState } from './chain_work.js'

	let { goal }: { goal: GoalState } = $props()

	const statusLabel = $derived(
		goal.status === 'active'
			? t('kit.chat.focus_running')
			: goal.status === 'done'
				? t('kit.chat.focus_done')
				: t('kit.chat.focus_cancelled'),
	)
</script>

<div data-chain-goal-entry data-goal-status={goal.status}>
	<ChainOfThoughtStep
		icon="goal"
		label={goal.title || t('kit.chat.goal_label')}
		status={goal.status === 'active' ? 'active' : 'complete'}
		expandable={false}
	>
		{#snippet detail()}
			{#if goal.brief}
				<span class="shrink-0">·</span>
				<span class="min-w-0 truncate text-muted-foreground" title={goal.brief}>{goal.brief}</span>
			{/if}
		{/snippet}
		{#snippet trailing()}
			<span class="shrink-0 text-xs text-muted-foreground">{statusLabel}</span>
		{/snippet}
	</ChainOfThoughtStep>
</div>
