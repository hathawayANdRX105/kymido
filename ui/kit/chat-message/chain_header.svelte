<script lang="ts">
	// 工作记录头部：只占一行，整行是折叠触发器，图标列与列表所有行共用一列。
	//   运行中——点阵 + 当前 focus（标题 简要）+ 活动动画 + 实时耗时；
	//   完成后——goal 图标 + 目标（收起时单行省略，展开后完整换行显示）。
	// 展开时本行图标列向下延伸导轨，与列表第一个节点连成一条线。
	import { t } from '$i18n/index.svelte.js'
	import { ChainOfThoughtHeader } from '$kit/chain-of-thought/index.js'
	import { ThinkingMatrix } from '$kit/dot-matrix/index.js'
	import { cn } from '$helper/utils.js'
	import { Icon } from '$ui/icon/index.js'
	import { ActivityIcon } from '$ui/icon/animated/activity/index.js'
	import BlurLine from './blur_line.svelte'
	import ChainSummary from './chain_summary.svelte'
	import { chainPhaseOf, isChainPartActive, type ChainPart } from './chain_phase.js'
	import { activeFocus, activityOfPart, latestFocus, type ChainWork } from './chain_work.js'
	import type { ChatMessage } from './types.js'

	let {
		message,
		work,
		elapsedLabel,
		stalled,
		latestPart,
		open,
		hasRows,
	}: {
		message: ChatMessage
		work: ChainWork
		elapsedLabel: string
		stalled: boolean
		latestPart: ChainPart | null
		/** 面板是否展开：展开时本行向下连线。 */
		open: boolean
		/** 面板里是否有列表行：没有行时不画向下的线。 */
		hasRows: boolean
	} = $props()

	const streaming = $derived(message.status === 'streaming')
	const focus = $derived(activeFocus(work) ?? latestFocus(work))
	const matrixPhase = $derived.by(() => {
		const phase = chainPhaseOf(message)
		if (phase !== 'blocked') return phase
		return stalled ? 'blocked' : 'running'
	})
	const rail = $derived(open && hasRows ? 'out' : 'none')
	const goalTitle = $derived(work.goal?.title || t('kit.chat.goal_label'))
	const activity = $derived(activityOfPart(focus?.parts.at(-1)))
</script>

<ChainOfThoughtHeader {rail} iconSize={streaming ? 20 : 16}>
	{#snippet leading()}
		{#if streaming}
			<ThinkingMatrix phase={matrixPhase} active={streaming} size={20} dotSize={1.5} speed={1.1} />
		{:else}
			<Icon name="goal" size={16} class="size-4" />
		{/if}
	{/snippet}
	{#snippet trailing()}
		{#if streaming}
			{#if elapsedLabel}
				<span class="shrink-0 whitespace-nowrap tabular-nums">{elapsedLabel}</span>
			{/if}
		{:else if work.goal}
			<Icon
				name="chevron-down"
				size={14}
				class={cn('shrink-0 transition-transform duration-200', open ? 'rotate-180' : '')}
			/>
		{/if}
	{/snippet}
	{#if streaming}
		{#if focus}
			<span class="min-w-0 shrink-0 truncate" data-chain-progress>
				<BlurLine
					text={focus.kind === 'focus'
						? focus.title || t('kit.chat.untitled_focus')
						: t('kit.chat.intro')}
					keyValue={focus.id}
				/>
			</span>
			{#if focus.brief}
				<span class="min-w-0 flex-1 truncate text-muted-foreground" title={focus.brief}>
					{focus.brief}
				</span>
			{/if}
			{#if activity}
				<ActivityIcon kind={activity} size={14} active />
			{/if}
		{:else if latestPart}
			{#key latestPart.id}
				<ChainSummary part={latestPart} active={isChainPartActive(message, latestPart)} />
			{/key}
		{:else}
			<span class="truncate">{t('kit.chat.chain')}</span>
		{/if}
	{:else if work.goal}
		<!-- 收起时单行省略；展开后完整换行显示。 -->
		<span
			class={cn('min-w-0 flex-1', open ? 'break-words' : 'truncate')}
			title={work.goal.brief || goalTitle}
			data-chain-goal
		>
			{goalTitle}
		</span>
	{:else}
		<span class="truncate">{t('kit.chat.chain')}</span>
	{/if}
</ChainOfThoughtHeader>
