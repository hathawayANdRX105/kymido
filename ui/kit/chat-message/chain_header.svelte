<script lang="ts">
	// 工作记录头部：
	//   运行中——点阵 + 耗时；第二行显示当前 focus（最新进度就是 focus）。
	//   完成后——第一行 goal 目标独占一行；第二行才是思考/工具/失败次数 + 耗时。
	import { formatKey, t } from '$i18n/index.svelte.js'
	import { ChainOfThoughtHeader } from '$kit/chain-of-thought/index.js'
	import { ThinkingMatrix } from '$kit/dot-matrix/index.js'
	import { Icon, type IconName } from '$ui/icon/index.js'
	import { ActivityIcon } from './activity/index.js'
	import BlurLine from './blur_line.svelte'
	import ChainSummary from './chain_summary.svelte'
	import RollingNumber from './rolling_number.svelte'
	import { chainPhaseOf, isChainPartActive, type ChainPart } from './chain_phase.js'
	import {
		activeFocus,
		activityOfPart,
		chainWorkCounts,
		latestFocus,
		type ChainWork,
	} from './chain_work.js'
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
	const activity = $derived(focus ? activityOfPart(focus.parts.at(-1)) : activityOfPart(latestPart ?? undefined))
	const matrixPhase = $derived.by(() => {
		const phase = chainPhaseOf(message)
		if (phase !== 'blocked') return phase
		return stalled ? 'blocked' : 'running'
	})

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

	const focusTitle = $derived(
		focus ? (focus.kind === 'focus' ? focus.title || t('kit.chat.untitled_focus') : t('kit.chat.intro')) : '',
	)
	const showFallback = $derived(
		!streaming && stats.length === 0 && !elapsedLabel && !work.goal,
	)
	const showStreamingLabel = $derived(streaming && !focus && !latestPart && !work.goal)
</script>

<ChainOfThoughtHeader>
	<span class="flex min-w-0 flex-1 flex-col gap-1 text-left text-sm">
		{#if streaming}
			<span class="flex min-w-0 items-center gap-2 leading-5">
				<ThinkingMatrix
					phase={matrixPhase}
					active={streaming}
					size={20}
					dotSize={1.5}
					speed={1.1}
				/>
				{#if showStreamingLabel}
					<span class="shrink-0">{t('kit.chat.chain')}</span>
				{/if}
				{#if elapsedLabel}
					<span class="ml-auto shrink-0 whitespace-nowrap tabular-nums">{elapsedLabel}</span>
				{/if}
			</span>
			<span class="block min-w-0 leading-5" data-chain-progress>
				{#if focus}
					<span class="flex min-w-0 items-center gap-2">
						{#if activity}
							<ActivityIcon kind={activity} size={14} active />
						{/if}
						<Icon name="focus" size={14} class="size-3.5 shrink-0 text-muted-foreground/80" />
						<span class="min-w-0 flex-1">
							<BlurLine text={focusTitle} keyValue={focus.id} />
						</span>
						{#if focus.brief}
							<span class="min-w-0 max-w-[45%] shrink-0 truncate text-muted-foreground" title={focus.brief}>
								· {focus.brief}
							</span>
						{/if}
					</span>
				{:else if work.goal}
					<span class="flex min-w-0 items-center gap-2">
						<Icon name="goal" size={14} class="size-3.5 shrink-0 text-muted-foreground/80" />
						<span class="min-w-0 flex-1">
							<BlurLine text={work.goal.title || t('kit.chat.goal_label')} keyValue={work.goal.title} />
						</span>
					</span>
				{:else if latestPart}
					{#key latestPart.id}
						<ChainSummary part={latestPart} active={isChainPartActive(message, latestPart)} />
					{/key}
				{/if}
			</span>
		{:else}
			{#if work.goal}
				<span class="flex min-w-0 items-center gap-2 leading-5" data-chain-goal title={work.goal.brief || work.goal.title}>
					<Icon name="goal" size={16} class="size-4 shrink-0" />
					<span class="min-w-0 flex-1 break-words">{work.goal.title || t('kit.chat.goal_label')}</span>
				</span>
			{:else if showFallback}
				<span class="block leading-5">{t('kit.chat.chain')}</span>
			{/if}
			{#if stats.length > 0 || elapsedLabel}
				<span class="flex min-w-0 items-center gap-2 leading-5" data-chain-secondary>
					{#each stats as stat, index (stat.key)}
						{#if index > 0}
							<span class="shrink-0" aria-hidden="true">·</span>
						{/if}
						<span class="flex shrink-0 items-center gap-1" data-chain-stats>
							<Icon
								name={stat.icon}
								size={16}
								class="size-4 {stat.tone ?? 'text-muted-foreground/80'}"
							/>
							<RollingNumber value={stat.value} label={stat.label} class={stat.tone} />
						</span>
					{/each}
					{#if elapsedLabel}
						<span class="ml-auto shrink-0 whitespace-nowrap tabular-nums">{elapsedLabel}</span>
					{/if}
				</span>
			{/if}
		{/if}
	</span>
</ChainOfThoughtHeader>
