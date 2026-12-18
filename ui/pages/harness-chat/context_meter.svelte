<script lang="ts">
	// 上下文用量环：已用 token 占模型上下文窗口的比例。
	// 数据当前来自页面估算；ACP 上报真实 usage 后只需替换数据源。
	import * as Popover from '$kit/popover/index.js'
	import { t } from '$i18n/index.svelte.js'
	import { compactTokens, type ContextUsage } from './view_model.js'

	let {
		usage = { inputTokens: 0, outputTokens: 0, reasoningTokens: 0 },
		maxTokens = 0,
	}: {
		usage: ContextUsage
		maxTokens: number
	} = $props()

	const radius = 7
	const circumference = 2 * Math.PI * radius
	const usedTokens = $derived(
		(Number.isFinite(usage.inputTokens) ? usage.inputTokens : 0) +
			(Number.isFinite(usage.outputTokens) ? usage.outputTokens : 0) +
			(Number.isFinite(usage.reasoningTokens) ? usage.reasoningTokens : 0),
	)
	const percent = $derived(maxTokens > 0 ? Math.min(100, (usedTokens / maxTokens) * 100) : 0)
	const dashOffset = $derived(circumference * (1 - percent / 100))
	const percentLabel = $derived(
		usedTokens === 0
			? '0%'
			: percent < 0.1
				? '<0.1%'
				: percent < 1
					? `${percent.toFixed(1)}%`
					: `${Math.round(percent)}%`,
	)
	const rows = $derived([
		{ label: t('harness.context.input'), value: usage.inputTokens },
		{ label: t('harness.context.output'), value: usage.outputTokens },
		{ label: t('harness.context.reasoning'), value: usage.reasoningTokens },
	])


</script>

<Popover.Root>
	<Popover.Trigger>
		{#snippet child({ props })}
			<button
				{...props}
				type="button"
				class="flex h-6 items-center gap-1.5 rounded-full px-1.5 text-[0.62rem] font-medium text-muted-foreground transition-colors hover:bg-muted/40 hover:text-foreground"
				aria-label={t('harness.context.title')}
			>
				<svg width="16" height="16" viewBox="0 0 20 20" aria-hidden="true">
					<circle
						cx="10"
						cy="10"
						r={radius}
						fill="none"
						stroke="currentColor"
						stroke-width="2"
						opacity="0.25"
					/>
					<circle
						cx="10"
						cy="10"
						r={radius}
						fill="none"
						stroke="currentColor"
						stroke-width="2"
						stroke-linecap="round"
						stroke-dasharray="{circumference} {circumference}"
						stroke-dashoffset={dashOffset}
						style="transform-origin: center; transform: rotate(-90deg);"
					/>
				</svg>
				<span class="font-mono tabular-nums">{percentLabel}</span>
			</button>
		{/snippet}
	</Popover.Trigger>
	<Popover.Content side="top" align="end" class="w-60 p-3">
		<div class="flex items-center justify-between gap-3 text-xs">
			<span class="font-medium">{t('harness.context.title')}</span>
			<span class="font-mono text-[0.65rem] tabular-nums text-muted-foreground">
				{compactTokens(usedTokens)} / {compactTokens(maxTokens)}
			</span>
		</div>
		<div class="mt-2 h-1 overflow-hidden rounded-full bg-muted">
			<div class="h-full rounded-full bg-foreground/70" style:width={`${percent}%`}></div>
		</div>
		<dl class="mt-2.5 space-y-1">
			{#each rows as row (row.label)}
				<div class="flex items-center justify-between text-[0.68rem]">
					<dt class="text-muted-foreground">{row.label}</dt>
					<dd class="font-mono tabular-nums text-muted-foreground/80">{compactTokens(row.value)}</dd>
				</div>
			{/each}
		</dl>
		<p class="mt-2 text-[0.6rem] text-muted-foreground/50">{t('harness.context.estimated')}</p>
	</Popover.Content>
</Popover.Root>
