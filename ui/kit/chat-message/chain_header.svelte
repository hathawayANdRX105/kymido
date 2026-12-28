<script lang="ts">
	// 工作记录头部：整块是折叠触发器，内部按行组合子组件，所有文字列与列表标题共用一条左对齐线。
	//   运行中——行 1 点阵 +（无焦点时的兜底标签）+ 耗时；行 2 当前 focus（ChainHeaderProgress）。
	//   完成后——行 1 goal 目标独占一行（ChainHeaderGoal）；行 2 统计 + 耗时（ChainHeaderStats）。
	// goal 只在这里出现一次，展开列表里不再重复。
	import { t } from '$i18n/index.svelte.js'
	import { ChainOfThoughtHeader } from '$kit/chain-of-thought/index.js'
	import { ThinkingMatrix } from '$kit/dot-matrix/index.js'
	import ChainHeaderGoal from './chain_header_goal.svelte'
	import ChainHeaderProgress from './chain_header_progress.svelte'
	import ChainHeaderRow from './chain_header_row.svelte'
	import ChainHeaderStats from './chain_header_stats.svelte'
	import { chainPhaseOf, type ChainPart } from './chain_phase.js'
	import { activeFocus, chainWorkCounts, latestFocus, type ChainWork } from './chain_work.js'
	import type { ChatMessage } from './types.js'

	let {
		message,
		work,
		elapsedLabel,
		stalled,
		latestPart,
	}: {
		message: ChatMessage
		work: ChainWork
		elapsedLabel: string
		stalled: boolean
		latestPart: ChainPart | null
	} = $props()

	const streaming = $derived(message.status === 'streaming')
	const counts = $derived(chainWorkCounts(work))
	const focus = $derived(activeFocus(work) ?? latestFocus(work))
	const matrixPhase = $derived.by(() => {
		const phase = chainPhaseOf(message)
		if (phase !== 'blocked') return phase
		return stalled ? 'blocked' : 'running'
	})
	const showFallback = $derived(!streaming && counts.reasoning + counts.tools === 0 && !elapsedLabel && !work.goal)
	const showStreamingLabel = $derived(streaming && !focus && !latestPart && !work.goal)
</script>

<ChainOfThoughtHeader>
	<span class="flex min-w-0 flex-1 flex-col gap-1 text-left text-sm">
		{#if streaming}
			<ChainHeaderRow>
				{#snippet leading()}
					<ThinkingMatrix
						phase={matrixPhase}
						active={streaming}
						size={20}
						dotSize={1.5}
						speed={1.1}
					/>
				{/snippet}
				{#if showStreamingLabel}
					<span class="shrink-0">{t('kit.chat.chain')}</span>
				{/if}
				{#snippet trailing()}
					{#if elapsedLabel}
						<span class="whitespace-nowrap tabular-nums">{elapsedLabel}</span>
					{/if}
				{/snippet}
			</ChainHeaderRow>
			<span class="block min-w-0" data-chain-progress>
				<ChainHeaderProgress {message} {focus} goal={work.goal} {latestPart} />
			</span>
		{:else if work.goal}
			<ChainHeaderGoal goal={work.goal} />
			<ChainHeaderStats {work} {elapsedLabel} />
		{:else}
			{#if showFallback}
				<ChainHeaderRow gutter>
					<span>{t('kit.chat.chain')}</span>
				</ChainHeaderRow>
			{/if}
			<ChainHeaderStats {work} {elapsedLabel} />
		{/if}
	</span>
</ChainOfThoughtHeader>
