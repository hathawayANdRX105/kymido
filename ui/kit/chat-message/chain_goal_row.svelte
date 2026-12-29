<script lang="ts">
	// 列表里的 goal 折叠行（运行中）：主线目标本身也是一个可折叠节点。
	// 收起时目标单行省略；点击展开后在行内显示完整目标与说明。
	// 详情放在行的内容列里（不是行下方），所以图标列贯通整行，竖线不会断开。
	import { t } from '$i18n/index.svelte.js'
	import { ChainRow, type ChainRail } from '$kit/chain-of-thought/index.js'
	import * as Collapsible from '$kit/collapsible/index.js'
	import { cn } from '$helper/utils.js'
	import type { GoalState } from './chain_work.js'

	let { goal, rail = 'none', gap = 16 }: { goal: GoalState; rail?: ChainRail; gap?: number } = $props()

	const title = $derived(goal.title || t('kit.chat.goal_label'))
</script>

<div data-entry-kind="goal-target" data-chain-goal-row>
	<!-- goal 与下面第一个 focus 之间留 16px。 -->
	<ChainRow icon="goal" {rail} {gap}>
		{#snippet content()}
			<Collapsible.Root class="min-w-0 flex-1">
				<Collapsible.Trigger class="flex w-full min-w-0 items-center gap-2 text-left">
					<span class="min-w-0 flex-1 truncate" title={goal.brief || title}>{title}</span>
				</Collapsible.Trigger>
				<Collapsible.Content class="min-w-0">
					<div
						class="mt-1 mb-1 max-h-64 overflow-auto rounded-md bg-muted/40 px-2.5 py-2 text-xs leading-5 whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
					>
						<div class={cn('text-foreground/90')}>{title}</div>
						{#if goal.brief}
							<div class="mt-1">{goal.brief}</div>
						{/if}
					</div>
				</Collapsible.Content>
			</Collapsible.Root>
		{/snippet}
	</ChainRow>
</div>
