<script lang="ts">
	// 完成态头部第一行：goal 图标 + 目标整行（只有目标，不带统计）。
	// 图标与列表的 focus 图标同一列，目标文字与 focus 标题同一列。
	import { t } from '$i18n/index.svelte.js'
	import { Icon } from '$ui/icon/index.js'
	import ChainHeaderRow from './chain_header_row.svelte'
	import type { GoalState } from './chain_work.js'

	let { goal }: { goal: GoalState } = $props()
</script>

<ChainHeaderRow data-chain-goal title={goal.brief || goal.title}>
	{#snippet leading()}
		<Icon name="goal" size={16} class="size-4 shrink-0" />
	{/snippet}
	<span class="min-w-0 flex-1 break-words">{goal.title || t('kit.chat.goal_label')}</span>
</ChainHeaderRow>
