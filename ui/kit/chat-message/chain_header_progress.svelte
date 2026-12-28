<script lang="ts">
	// 运行态头部第二行：当前 focus（keyframe 图标 + 标题 + brief，活动动画在右侧）。
	// 还没有 focus 时退回 goal 标题或最新片段摘要；文字列始终与列表标题对齐。
	import { t } from '$i18n/index.svelte.js'
	import { Icon } from '$ui/icon/index.js'
	import { ActivityIcon } from './activity/index.js'
	import BlurLine from './blur_line.svelte'
	import ChainHeaderRow from './chain_header_row.svelte'
	import ChainSummary from './chain_summary.svelte'
	import { isChainPartActive, type ChainPart } from './chain_phase.js'
	import { activityOfPart, type ChainFocusGroup, type GoalState } from './chain_work.js'
	import type { ChatMessage } from './types.js'

	let {
		message,
		focus,
		goal,
		latestPart,
	}: {
		message: ChatMessage
		focus: ChainFocusGroup | null
		goal: GoalState | null
		latestPart: ChainPart | null
	} = $props()

	const activity = $derived(focus ? activityOfPart(focus.parts.at(-1)) : null)
	const focusTitle = $derived(
		focus
			? focus.kind === 'focus'
				? focus.title || t('kit.chat.untitled_focus')
				: t('kit.chat.intro')
			: '',
	)
</script>

{#if focus}
	<ChainHeaderRow>
		{#snippet leading()}
			<Icon name="keyframe" size={16} class="size-4" />
		{/snippet}
		<span class="min-w-0 flex-1">
			<BlurLine text={focusTitle} keyValue={focus.id} />
		</span>
		{#if focus.brief}
			<span class="min-w-0 max-w-[45%] shrink-0 truncate text-muted-foreground" title={focus.brief}>
				· {focus.brief}
			</span>
		{/if}
		{#snippet trailing()}
			{#if activity}
				<ActivityIcon kind={activity} size={14} active />
			{/if}
		{/snippet}
	</ChainHeaderRow>
{:else if goal}
	<ChainHeaderRow>
		{#snippet leading()}
			<Icon name="goal" size={16} class="size-4" />
		{/snippet}
		<span class="min-w-0 flex-1">
			<BlurLine text={goal.title || t('kit.chat.goal_label')} keyValue={goal.title} />
		</span>
	</ChainHeaderRow>
{:else if latestPart}
	<ChainHeaderRow gutter>
		{#key latestPart.id}
			<ChainSummary part={latestPart} active={isChainPartActive(message, latestPart)} />
		{/key}
	</ChainHeaderRow>
{/if}
